"""Step functions the Dagster assets call. Plain functions, no asset decorators.

Every database statement stays in the library modules these call.
"""

import contextlib
import logging
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import dagster as dg
import psycopg
from psycopg.conninfo import conninfo_to_dict

from fire_exposure import (
    budget,
    catchup,
    db,
    heat_mask,
    landing,
    publish,
    runlog,
    s3,
    verify,
)
from fire_exposure.cli import hotspots as cli_hotspots
from fire_exposure.config import Paths
from fire_exposure.exposure import DEFAULT_PROFILE, ExposureResult, compute_exposure
from fire_exposure.load.abs import AbsLoadResult, load_abs
from fire_exposure.load.buildings import BuildingLoadResult, load_buildings
from fire_exposure.sources import firms, osm
from fire_exposure.sources.abs import DATASETS, fetch_abs

logger = logging.getLogger(__name__)

AREA_KEY = "wa"
MASK = "***"


def run_kind(tags: Mapping[str, str]) -> str:
    """The `meta.run` kind for a Dagster run, from its tags."""
    if "dagster/backfill" in tags:
        return "backfill"
    if "dagster/schedule_name" in tags:
        return "daily"
    return "manual"


def scrub(text: str, secrets: Sequence[str]) -> str:
    """Replace each non-empty secret with a mask, longest first."""
    for secret in sorted(secrets, key=len, reverse=True):
        if secret:
            text = text.replace(secret, MASK)
    return text


def dsn_secrets(dsn: str) -> list[str]:
    """The DSN itself plus its password, when one can be parsed out."""
    secrets = [dsn]
    try:
        password = conninfo_to_dict(dsn).get("password")
    except psycopg.ProgrammingError:
        return secrets
    if password:
        secrets.append(str(password))
    return secrets


@contextlib.contextmanager
def failures_scrubbed(secrets: Sequence[str]) -> Iterator[None]:
    """Turn any failure into a `dg.Failure` whose text has the secrets masked.

    `from None` keeps the original exception, and so its raw text, out of the
    Dagster event log.
    """
    try:
        yield
    except Exception as exc:
        if isinstance(exc, dg.Failure) and exc.description:
            text = exc.description
        else:
            text = f"{type(exc).__name__}: {exc}"
        raise dg.Failure(description=scrub(text, secrets)) from None


@contextlib.contextmanager
def tracked_run(
    conn: psycopg.Connection[Any], *, kind: str, day: date | None, dagster_run_id: str
) -> Iterator[runlog.Run]:
    """Record a `meta.run` row for the body, closing it as succeeded or failed."""
    run = runlog.start(conn, kind, day)
    run.counts["dagster_run_id"] = dagster_run_id
    try:
        yield run
    except BaseException:
        with contextlib.suppress(Exception):
            runlog.fail(conn, run)
        raise
    runlog.finish(conn, run)


def fetch_firms(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    day: date,
    *,
    key: str,
    opener: Callable[..., Any] | None,
    paths: Paths,
) -> None:
    """Land each sensor's body for `day` and log it.

    This mirrors `cli.hotspots._fetch` because that function reads a
    module-level opener that a Dagster resource cannot inject.
    """
    area = firms.load_areas()[AREA_KEY]
    availability: firms.Availability | None = None
    for sensor in firms.sensors_for(AREA_KEY, day):
        with runlog.step(run, f"fetch:{sensor}"):
            if availability is None:
                availability = firms.availability(key, opener, paths.interim / "firms")
            source = firms.route(sensor, day, availability)
            if source is None:
                dates = run.counts.setdefault("unavailable", {}).setdefault(sensor, [])
                dates.append(day.isoformat())
                logger.info("%s unavailable on %s", sensor, day.isoformat())
                continue
            body = firms.fetch_source_day(key, source, day, area.bbox, opener)
            stamp = datetime.now(UTC)
            landed = landing.store_raw(
                "firms_" + source.lower(),
                stamp,
                f"{source}_{day.isoformat()}.csv",
                body.body,
                paths=paths,
            )
            landing.record_fetch(
                conn,
                url=body.url_redacted,
                landed=landed,
                fetched_at=stamp,
                run_id=run.run_id,
            )
            run.counts.setdefault("fetched", {})[sensor] = {
                "source": source,
                "sha256": landed.sha256,
                "bytes": landed.size,
            }
            logger.info("%s landed %s", sensor, landed.relative_path)


def sp_due_dates(
    dsn: str,
    *,
    key: str,
    opener: Callable[..., Any] | None,
    paths: Paths,
) -> list[date]:
    """The dates with an NRT slice that SP now covers, oldest first.

    The availability table is fetched once, through the daily cache.
    """
    availability = firms.availability(key, opener, paths.interim / "firms")
    with db.connect(dsn) as conn:
        return catchup.sp_due(conn, availability, AREA_KEY)


def load_hotspots(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    day: date,
    *,
    paths: Paths,
    dsn: str,
) -> None:
    """Replace each sensor-day slice from the newest landed body.

    Reuses the CLI load, so this package holds no SQL.
    """
    area = firms.load_areas()[AREA_KEY]
    sensors = firms.sensors_for(AREA_KEY, day)
    request = cli_hotspots.Request(day, area, sensors, dsn, None, False, False)
    cli_hotspots._load(conn, run, request, paths)


def compute_daily(
    conn: psycopg.Connection[Any], run: runlog.Run, day: date
) -> ExposureResult:
    """Compute one UTC day of exposure under the default filter profile."""
    with runlog.step(run, "exposure"):
        return compute_exposure(conn, run, day, profile=DEFAULT_PROFILE)


def rebuild_heat_mask(
    conn: psycopg.Connection[Any], run: runlog.Run
) -> heat_mask.HeatMaskResult:
    """Rebuild ref.static_heat_source from the detection history."""
    with runlog.step(run, "heat_mask"):
        return heat_mask.build_heat_mask(conn, run)


def budget_gate(
    urls: Sequence[str],
    *,
    opener: Callable[..., Any] | None,
    yes: bool,
    threshold_mb: float,
) -> str:
    """Estimate the download and refuse when over the threshold without `yes`."""
    estimate = budget.estimate(urls, head=lambda u: budget.head(u, opener=opener))
    report = estimate.report(threshold_mb)
    if estimate.over(int(threshold_mb * budget.MB)) and not yes:
        raise dg.Failure(
            description="refusing to download: over the threshold. "
            + report
            + " Set yes or raise threshold_mb in the run config."
        )
    return report


def refresh_abs(
    dsn: str,
    *,
    paths: Paths,
    opener: Callable[..., Any] | None,
    yes: bool,
    threshold_mb: float,
) -> tuple[str, AbsLoadResult]:
    """Gate, download and load the ABS layers; return the report and the result."""
    report = budget_gate(
        [d.url for d in DATASETS], opener=opener, yes=yes, threshold_mb=threshold_mb
    )
    as_of = datetime.now(UTC).replace(microsecond=0)
    with db.connect(dsn) as conn:
        landed = fetch_abs(conn, as_of=as_of, paths=paths, get_opener=opener)
    by_dataset = {item.dataset: item.path for item in landed}
    result = load_abs(
        dsn,
        area_key=AREA_KEY,
        mb_shapefile=by_dataset["abs_mb_2021"],
        poa_shapefile=by_dataset["abs_poa_2021"],
        counts_workbook=by_dataset["abs_mb_counts_2021"],
        allocation_workbook=by_dataset["abs_mb_poa_2021"],
        workdir=paths.interim / "abs",
    )
    return report, result


def refresh_osm(
    dsn: str,
    *,
    paths: Paths,
    opener: Callable[..., Any] | None,
    yes: bool,
    threshold_mb: float,
) -> tuple[str, str, BuildingLoadResult | None]:
    """Resolve the newest served extract, then gate, download and load it.

    Returns the report, the extract name and the load result. The result is
    None when the extract is already loaded or not newer than the loaded
    building version; the report then says nothing was downloaded, and neither
    the size gate nor the osmium check runs.
    """
    resolution = osm.resolve_served(opener=opener)
    extract = resolution.extract
    prefix = resolution.message()
    with db.connect(dsn) as conn:
        reason = osm.skip_reason(conn, extract)
    if reason is not None:
        return (
            (reason if prefix is None else prefix + "\n" + reason),
            extract.name,
            None,
        )
    report = budget_gate(
        [extract.url], opener=opener, yes=yes, threshold_mb=threshold_mb
    )
    osm.require_osmium()
    area = firms.load_areas()[AREA_KEY]
    with db.connect(dsn) as conn:
        landed, _ = osm.fetch_osm(
            conn, extract=extract, area=area, paths=paths, get_opener=opener
        )
    result = load_buildings(dsn, pbf=landed.path)
    return (report if prefix is None else prefix + "\n" + report), extract.name, result


def verify_dea(
    dsn: str, run_date: date, *, paths: Paths, opener: Callable[..., Any] | None
) -> verify.VerifyResult:
    """Verify FIRMS against DEA for the window ending on or before `run_date`."""
    with contextlib.closing(db.connect(dsn)) as conn:
        return verify.run_verify(conn, run_date, paths=paths, opener=opener)


@dataclass(frozen=True)
class SiteResult:
    uploaded: int
    unchanged: int
    deleted: int
    latest_date: date | None


def publish_site(
    dsn: str,
    *,
    bucket: str,
    distribution_id: str,
    store: s3.ObjectStore,
    caller_reference: str,
) -> SiteResult:
    """Publish the site to a temporary directory, sync it to the bucket and invalidate.

    The temporary directory is removed afterwards, whatever happens.
    """
    with tempfile.TemporaryDirectory() as tmp:
        site_dir = Path(tmp) / "site"
        with db.connect(dsn) as conn:
            published = publish.publish(conn, site_dir)
        synced = s3.sync_tree(store, bucket, site_dir)
    s3.invalidate(store, distribution_id, caller_reference=caller_reference)
    return SiteResult(
        len(synced.uploaded),
        len(synced.unchanged),
        len(synced.deleted),
        published.latest_date,
    )
