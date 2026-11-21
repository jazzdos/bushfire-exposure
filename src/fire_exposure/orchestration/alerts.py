"""Run sensors: a Discord alert for any failed run and a Kuma heartbeat.

Both URLs are secrets. Every request runs under `steps.failures_scrubbed` and
a `SecretFilter` on this module's logger, and only fixed text is logged.
"""

import contextlib
import json
import logging
import urllib.request
from collections.abc import Iterator

import dagster as dg

from fire_exposure.http import SecretFilter
from fire_exposure.orchestration import steps
from fire_exposure.orchestration.resources import Alerts, Opener

DAILY_SCHEDULE = "daily_refresh"
USER_AGENT = "fire-exposure-alerts"
TIMEOUT_SECONDS = 10
MESSAGE_LIMIT = 1900

logger = logging.getLogger(__name__)


@contextlib.contextmanager
def _masked(secrets: list[str]) -> Iterator[None]:
    """Mask the secrets on this module's logger for the duration of the block."""
    log_filter = SecretFilter(secrets)
    logger.addFilter(log_filter)
    try:
        yield
    finally:
        logger.removeFilter(log_filter)


def _send(opener: Opener | None, request: urllib.request.Request) -> None:
    send = opener or urllib.request.urlopen
    with send(request, timeout=TIMEOUT_SECONDS) as response:
        response.read()


def post_discord(
    opener: Opener | None, url: str, text: str, *, secrets: list[str] | None = None
) -> None:
    """POST `text` to a Discord webhook; any failure becomes a masked Failure."""
    secrets = [url] if secrets is None else secrets
    body = json.dumps({"content": text[:MESSAGE_LIMIT]}).encode()
    with steps.failures_scrubbed(secrets), _masked(secrets):
        request = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
        )
        _send(opener, request)


def ping_kuma(
    opener: Opener | None, url: str, *, secrets: list[str] | None = None
) -> None:
    """GET the Kuma push URL as given; any failure becomes a masked Failure."""
    secrets = [url] if secrets is None else secrets
    with steps.failures_scrubbed(secrets), _masked(secrets):
        request = urllib.request.Request(url, method="GET")
        _send(opener, request)


def failure_message(context: dg.RunFailureSensorContext) -> str:
    """Name the job, partition, failed steps and run id, without error text."""
    run = context.dagster_run
    partition = run.tags.get("dagster/partition", "none")
    steps_failed = sorted(
        {
            event.step_key
            for event in context.get_step_failure_events()
            if event.step_key
        }
    )
    return (
        f"Run failed: job {run.job_name}, partition {partition}, "
        f"steps {', '.join(steps_failed) or 'run level'}, run id {run.run_id}"
    )


@dg.run_failure_sensor
def run_failure_alert(
    context: dg.RunFailureSensorContext,
    alerts: Alerts,
    opener: dg.ResourceParam[Opener | None],
) -> None:
    """Post one Discord message per failed run, for every job."""
    post_discord(
        opener,
        alerts.webhook_url,
        failure_message(context),
        secrets=alerts.secrets(),
    )
    with _masked(alerts.secrets()):
        logger.info("posted failure alert for job %s", context.dagster_run.job_name)


@dg.run_status_sensor(run_status=dg.DagsterRunStatus.SUCCESS)
def kuma_heartbeat(
    context: dg.RunStatusSensorContext,
    alerts: Alerts,
    opener: dg.ResourceParam[Opener | None],
) -> None:
    """Ping Kuma after a successful run of the daily schedule, and only then."""
    run = context.dagster_run
    if run.tags.get("dagster/schedule_name") != DAILY_SCHEDULE:
        return
    if run.status != dg.DagsterRunStatus.SUCCESS:
        return
    ping_kuma(opener, alerts.kuma_push_url, secrets=alerts.secrets())
    with _masked(alerts.secrets()):
        logger.info("pinged heartbeat for job %s", run.job_name)
