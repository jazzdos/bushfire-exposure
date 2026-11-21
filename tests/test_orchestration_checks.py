"""Tests for the freshness check, the failure alert and the Kuma heartbeat."""

import json
import logging
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg
import pytest

import exposure_helpers as eh
import test_orchestration
from fire_exposure import checks, freshness
from fire_exposure.orchestration import alerts, asset_checks, definitions
from fire_exposure.orchestration.resources import Alerts
from test_orchestration import DAY, Orch

# Re-exported so pytest finds the database-backed fixtures in this module.
bare = test_orchestration.bare
orch = test_orchestration.orch

WEBHOOK = "https://hooks.example/test-webhook"
KUMA = "https://kuma.example/push/test"
ORCHESTRATION = Path(__file__).resolve().parents[1] / "src/fire_exposure/orchestration"
NOW = datetime(2026, 11, 20, 12, 0, tzinfo=UTC)


class FakeResponse:
    status = 200

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def read(self) -> bytes:
        return b"ok"


class FakeOpener:
    """Records (method, url, body) for each request and opens no socket."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, bytes | None]] = []

    def __call__(self, request: Any, timeout: float | None = None) -> FakeResponse:
        self.calls.append((request.get_method(), request.full_url, request.data))
        return FakeResponse()

    def to(self, url: str) -> list[tuple[str, str, bytes | None]]:
        return [call for call in self.calls if call[1] == url]


class LeakyOpener:
    """Raises an OSError whose text carries the request URL."""

    def __call__(self, request: Any, timeout: float | None = None) -> FakeResponse:
        raise OSError(f"connection refused for {request.full_url}")


@dg.asset(partitions_def=definitions.DAILY)
def boom_asset() -> None:
    raise RuntimeError("stub failure")


@dg.asset(partitions_def=definitions.DAILY)
def fine_asset() -> None:
    return None


def _run(
    asset: dg.AssetsDefinition, tags: dict[str, str] | None = None
) -> tuple[dg.DagsterInstance, dg.ExecuteInProcessResult]:
    job = dg.define_asset_job("daily_assets", selection=[asset])
    instance = dg.DagsterInstance.ephemeral()
    result = (
        dg.Definitions(assets=[asset], jobs=[job])
        .resolve_job_def("daily_assets")
        .execute_in_process(
            partition_key="2026-11-18",
            instance=instance,
            raise_on_error=False,
            tags=tags,
        )
    )
    return instance, result


def _context(
    instance: dg.DagsterInstance,
    result: dg.ExecuteInProcessResult,
    event_type: dg.DagsterEventType,
    opener: Any,
) -> dg.RunStatusSensorContext:
    event = next(e for e in result.all_events if e.event_type == event_type)
    return dg.build_run_status_sensor_context(
        sensor_name="test",
        dagster_event=event,
        dagster_instance=instance,
        dagster_run=result.dagster_run,
        resources={
            "alerts": Alerts(webhook_url=WEBHOOK, kuma_push_url=KUMA),
            "opener": opener,
        },
    )


def _failure_context(opener: Any) -> dg.RunFailureSensorContext:
    instance, result = _run(boom_asset)
    context = _context(instance, result, dg.DagsterEventType.RUN_FAILURE, opener)
    return context.for_run_failure()


def _success_context(
    opener: Any, tags: dict[str, str] | None = None
) -> dg.RunStatusSensorContext:
    instance, result = _run(fine_asset, tags)
    return _context(instance, result, dg.DagsterEventType.RUN_SUCCESS, opener)


def _insert_hotspot_at(conn: Any, acquired_at: datetime) -> None:
    eh.add_hotspot(conn, "fresh", 0.0, 0.0, day=acquired_at.date())
    conn.execute("UPDATE core.hotspot SET acquired_at = %s", (acquired_at,))


@pytest.mark.db
@pytest.mark.parametrize(
    ("age_hours", "expected"), [(37, False), (35, True), (36, False)]
)
def test_freshness_by_age(db_dsn: str, age_hours: int, expected: bool) -> None:
    conn = eh.migrated(db_dsn)
    try:
        _insert_hotspot_at(conn, NOW - timedelta(hours=age_hours))
        result = freshness.check_freshness(conn, NOW)
    finally:
        conn.close()
    assert result.fresh is expected
    assert result.age == timedelta(hours=age_hours)
    assert result.limit == freshness.FRESHNESS_LIMIT


@pytest.mark.db
def test_freshness_fails_on_empty_table(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    try:
        result = freshness.check_freshness(conn, NOW)
    finally:
        conn.close()
    assert result.newest is None
    assert result.age is None
    assert result.fresh is False


def test_failure_sensor_posts_once_with_job_partition_and_step() -> None:
    opener = FakeOpener()
    alerts.run_failure_alert(_failure_context(opener))
    assert opener.to(KUMA) == []
    posts = opener.to(WEBHOOK)
    assert len(posts) == 1
    method, _, body = posts[0]
    assert method == "POST"
    assert body is not None
    text = json.loads(body)["content"]
    assert "daily_assets" in text
    assert "2026-11-18" in text
    assert "boom_asset" in text
    assert "stub failure" not in text


def test_heartbeat_pings_kuma_for_the_daily_schedule() -> None:
    opener = FakeOpener()
    context = _success_context(opener, {"dagster/schedule_name": "daily_refresh"})
    alerts.kuma_heartbeat(context)
    assert opener.calls == [("GET", KUMA, None)]


def test_heartbeat_ignores_runs_without_the_schedule_tag() -> None:
    opener = FakeOpener()
    alerts.kuma_heartbeat(_success_context(opener))
    assert opener.calls == []


def test_heartbeat_ignores_a_failed_run() -> None:
    opener = FakeOpener()
    instance, result = _run(boom_asset, {"dagster/schedule_name": "daily_refresh"})
    context = _context(instance, result, dg.DagsterEventType.RUN_FAILURE, opener)
    alerts.kuma_heartbeat(context)
    assert opener.calls == []


def test_sensor_errors_are_scrubbed(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="fire_exposure")
    with pytest.raises(dg.Failure) as info:
        alerts.run_failure_alert(_failure_context(LeakyOpener()))
    description = info.value.description or ""
    assert WEBHOOK not in description
    assert "***" in description
    assert WEBHOOK not in caplog.text
    assert KUMA not in caplog.text


def test_kuma_errors_are_scrubbed(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="fire_exposure")
    context = _success_context(
        LeakyOpener(), {"dagster/schedule_name": "daily_refresh"}
    )
    with pytest.raises(dg.Failure) as info:
        alerts.kuma_heartbeat(context)
    description = info.value.description or ""
    assert KUMA not in description
    assert "***" in description
    assert KUMA not in caplog.text


def test_malformed_urls_are_scrubbed_from_request_construction() -> None:
    bad_hook = "hooks.example/no-scheme-secret"
    bad_kuma = "kuma.example/no-scheme-secret"
    with pytest.raises(dg.Failure) as hook_info:
        alerts.post_discord(FakeOpener(), bad_hook, "text")
    assert bad_hook not in (hook_info.value.description or "")
    with pytest.raises(dg.Failure) as kuma_info:
        alerts.ping_kuma(FakeOpener(), bad_kuma)
    assert bad_kuma not in (kuma_info.value.description or "")


def test_daily_schedule_name_matches_the_schedule() -> None:
    assert alerts.DAILY_SCHEDULE == definitions.daily_refresh.name


def test_alert_urls_are_env_vars() -> None:
    resource = definitions.RESOURCES["alerts"]
    assert isinstance(resource, Alerts)
    assert isinstance(resource.webhook_url, dg.EnvVar)
    assert resource.webhook_url.env_var_name == "DISCORD_WEBHOOK_URL"
    assert isinstance(resource.kuma_push_url, dg.EnvVar)
    assert resource.kuma_push_url.env_var_name == "KUMA_PUSH_URL"


def test_sensors_are_registered_and_stopped() -> None:
    sensors = {s.name: s for s in definitions.defs.sensors or []}
    assert set(sensors) == {"run_failure_alert", "kuma_heartbeat"}
    for sensor in sensors.values():
        assert sensor.default_status == dg.DefaultSensorStatus.STOPPED


def test_orchestration_files_hold_no_sql_words() -> None:
    pattern = re.compile(r"(?<![A-Za-z_])(SELECT|INSERT|DELETE)(?![A-Za-z_])")
    hits = [
        path.name
        for path in ORCHESTRATION.rglob("*.py")
        if pattern.search(path.read_text(encoding="utf-8"))
    ]
    assert hits == []


# --- asset checks ------------------------------------------------------------

EXPECTED_ASSET = {
    "srid_not_9473": "hotspots",
    "nrt_slice_after_sp_fetch": "hotspots",
    "hotspot_count_above_p99": "hotspots",
    "buildings_exposed_above_poa_buildings": "exposure_daily",
    "exposure_change_vs_previous_date": "exposure_daily",
    "low_buildings_per_dwelling": "exposure_daily",
}
SEVEN = {*EXPECTED_ASSET, "hotspot_freshness"}
WALKTHROUGH = Path(__file__).resolve().parents[1] / "docs/walkthroughs/22-alerts.md"


def _spec(check: dg.AssetChecksDefinition) -> dg.AssetCheckSpec:
    (spec,) = check.check_specs
    return spec


def test_every_s19_check_is_covered_exactly_once() -> None:
    names = [_spec(c).name for c in asset_checks.ALL_CHECKS]
    s19 = {c.name for c in checks.load_checks()}
    assert sorted(names) == sorted({*s19, "hotspot_freshness"})
    assert set(names) - {"hotspot_freshness"} == s19


def test_blocking_follows_the_toml_and_targets_the_intended_asset() -> None:
    by_name = {_spec(c).name: c for c in asset_checks.ALL_CHECKS}
    for check in checks.load_checks():
        definition = by_name[check.name]
        assert _spec(definition).blocking is (check.severity == checks.BLOCKING)
        assert (
            _spec(definition).asset_key.to_user_string() == EXPECTED_ASSET[check.name]
        )
        assert _spec(definition).description == check.description


def test_freshness_check_exists_and_is_not_blocking() -> None:
    by_name = {_spec(c).name: _spec(c) for c in asset_checks.ALL_CHECKS}
    spec = by_name["hotspot_freshness"]
    assert spec.blocking is False
    assert spec.asset_key.to_user_string() == "hotspots"


def test_unmapped_check_name_raises_clearly(monkeypatch: pytest.MonkeyPatch) -> None:
    extra = checks.Check("brand_new", "advisory", "x", {}, "select 1")
    monkeypatch.setattr(checks, "load_checks", lambda: (extra,))
    with pytest.raises(ValueError, match="brand_new"):
        asset_checks.build_s19_checks()


def test_definitions_resolve_with_the_checks_in_the_daily_job() -> None:
    graph = definitions.defs.resolve_asset_graph()
    assert {k.name for k in graph.asset_check_keys} == {*SEVEN, "nrt_overdue"}
    job = definitions.defs.resolve_job_def("daily_assets")
    assert {k.name for k in job.asset_layer.asset_graph.asset_check_keys} >= SEVEN
    assert definitions.daily_job.selection is not None


def test_walkthrough_has_required_headings_in_order() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]


def _chain(
    orch: Orch,
    instance: dg.DagsterInstance,
    tags: dict[str, str] | None = None,
) -> dg.ExecuteInProcessResult:
    by_name = {a.key.to_user_string(): a for a in definitions.ALL_ASSETS}
    return dg.materialize(
        [*definitions.ALL_ASSETS, *asset_checks.ALL_CHECKS],
        selection=[
            by_name["firms_raw"],
            by_name["hotspots"],
            by_name["exposure_daily"],
        ],
        partition_key=DAY,
        resources=orch.resources,
        instance=instance,
        tags=tags,
        raise_on_error=False,
    )


def _make_bad_geometry_table(dsn: str) -> None:
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("CREATE TABLE core.bad_geom (g geometry(Point, 4326))")


def _materialized(result: dg.ExecuteInProcessResult, asset: str) -> bool:
    return any(
        e.asset_key == dg.AssetKey(asset)
        for e in result.get_asset_materialization_events()
    )


@pytest.mark.db
def test_blocking_check_stops_downstream_assets(orch: Orch) -> None:
    _make_bad_geometry_table(orch.dsn)
    result = _chain(orch, dg.DagsterInstance.ephemeral())
    assert not result.success
    assert _materialized(result, "hotspots")
    evaluations = {e.check_name: e for e in result.get_asset_check_evaluations()}
    srid = evaluations["srid_not_9473"]
    assert srid.passed is False
    assert srid.severity == dg.AssetCheckSeverity.ERROR
    assert not _materialized(result, "exposure_daily")


@pytest.mark.db
def test_happy_path_materializes_and_evaluates_all_seven(orch: Orch) -> None:
    result = _chain(orch, dg.DagsterInstance.ephemeral())
    assert result.success
    assert _materialized(result, "exposure_daily")
    evaluations = {e.check_name: e for e in result.get_asset_check_evaluations()}
    assert set(evaluations) == SEVEN
    assert evaluations["srid_not_9473"].passed
    assert evaluations["buildings_exposed_above_poa_buildings"].passed


@pytest.mark.db
def test_alert_urls_stay_out_of_runs_logs_and_captured_output(
    orch: Orch,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger="fire_exposure")
    hook = "https://hooks.example/" + uuid.uuid4().hex
    kuma = "https://kuma.example/push/" + uuid.uuid4().hex
    monkeypatch.setenv("DISCORD_WEBHOOK_URL", hook)
    monkeypatch.setenv("KUMA_PUSH_URL", kuma)
    tags = {"dagster/schedule_name": "daily_refresh"}
    instance = dg.DagsterInstance.ephemeral()

    good = _chain(orch, instance, tags)
    assert good.success
    ping_opener = FakeOpener()
    success_event = next(
        e for e in good.all_events if e.event_type == dg.DagsterEventType.RUN_SUCCESS
    )
    alerts.kuma_heartbeat(
        dg.build_run_status_sensor_context(
            sensor_name="kuma_heartbeat",
            dagster_event=success_event,
            dagster_instance=instance,
            dagster_run=good.dagster_run,
            resources={**definitions.RESOURCES, "opener": ping_opener},
        )
    )
    assert ping_opener.calls == [("GET", kuma, None)]

    _make_bad_geometry_table(orch.dsn)
    bad_instance = dg.DagsterInstance.ephemeral()
    bad = _chain(orch, bad_instance, tags)
    assert not bad.success
    hook_opener = FakeOpener()
    failure_event = next(
        e for e in bad.all_events if e.event_type == dg.DagsterEventType.RUN_FAILURE
    )
    alerts.run_failure_alert(
        dg.build_run_status_sensor_context(
            sensor_name="run_failure_alert",
            dagster_event=failure_event,
            dagster_instance=bad_instance,
            dagster_run=bad.dagster_run,
            resources={**definitions.RESOURCES, "opener": hook_opener},
        ).for_run_failure()
    )
    posts = [c for c in hook_opener.calls if c[0] == "POST"]
    assert len(posts) == 1
    assert posts[0][1] == hook

    texts = [caplog.text]
    for run, inst in ((good, instance), (bad, bad_instance)):
        texts.append(json.dumps(run.dagster_run.run_config))
        texts += [dg.serialize_value(e) for e in inst.all_logs(run.run_id)]
        texts.append(dg.serialize_value(inst.get_run_by_id(run.run_id)))
    for text in texts:
        assert hook not in text
        assert kuma not in text
