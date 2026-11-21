"""Dagster asset checks: the S19 data checks and one hotspot freshness check.

Each check in `checks.toml` becomes one asset check on the asset it guards, so
a failing blocking check stops the downstream assets of the run. Advisory
checks report a warning and never fail a run. The freshness check is not
blocking on purpose: it looks at the newest hotspot overall, so a blocking one
would hold back `exposure_daily` on every backfill of an old partition.

Checks are keyed by asset key rather than by asset object, so this module does
not import `definitions` (which imports it). It owns the shared daily
partitions definition for the same reason.
"""

import json
from datetime import UTC, date, datetime
from typing import Any, Final

import dagster as dg

from fire_exposure import catchup, checks, freshness
from fire_exposure.orchestration import steps
from fire_exposure.orchestration.resources import Database, DataPaths, FirmsKey, Opener
from fire_exposure.sources import firms

DAILY = dg.DailyPartitionsDefinition(start_date="2020-07-01", timezone="UTC")

HOTSPOTS: Final = dg.AssetKey("hotspots")
EXPOSURE_DAILY: Final = dg.AssetKey("exposure_daily")

# The asset each S19 check guards, by checks.toml name.
CHECK_ASSETS: Final[dict[str, dg.AssetKey]] = {
    "srid_not_9473": HOTSPOTS,
    "nrt_slice_after_sp_fetch": HOTSPOTS,
    "hotspot_count_above_p99": HOTSPOTS,
    "buildings_exposed_above_poa_buildings": EXPOSURE_DAILY,
    "exposure_change_vs_previous_date": EXPOSURE_DAILY,
    "low_buildings_per_dwelling": EXPOSURE_DAILY,
}

FRESHNESS_CHECK = "hotspot_freshness"
SAMPLE_ROWS = 10


def _sample(rows: tuple[tuple[Any, ...], ...]) -> Any:
    """The first rows as JSON-safe lists, with every value stringified."""
    return json.loads(
        json.dumps([list(row) for row in rows[:SAMPLE_ROWS]], default=str)
    )


def _build_check(check: checks.Check, asset: dg.AssetKey) -> dg.AssetChecksDefinition:
    blocking = check.severity == checks.BLOCKING
    severity = dg.AssetCheckSeverity.ERROR if blocking else dg.AssetCheckSeverity.WARN

    @dg.asset_check(
        asset=asset,
        name=check.name,
        description=check.description,
        blocking=blocking,
        partitions_def=DAILY,
    )
    def _check(
        context: dg.AssetCheckExecutionContext, database: Database
    ) -> dg.AssetCheckResult:
        day = date.fromisoformat(context.partition_key)
        with steps.failures_scrubbed(steps.dsn_secrets(database.dsn)):
            with database.open_connection() as conn:
                result = checks.run_check(conn, check, day)
        return dg.AssetCheckResult(
            passed=not result.failed,
            severity=severity,
            description=f"{check.description} Violating rows: {len(result.rows)}.",
            metadata={
                "row_count": len(result.rows),
                "rows": dg.MetadataValue.json(_sample(result.rows)),
            },
        )

    return _check


@dg.asset_check(
    asset=HOTSPOTS,
    name=FRESHNESS_CHECK,
    description="The newest hotspot is under 36 hours old.",
    blocking=False,
    partitions_def=DAILY,
)
def hotspot_freshness(
    context: dg.AssetCheckExecutionContext, database: Database
) -> dg.AssetCheckResult:
    """Judge the newest hotspot overall; non-blocking, see the module docstring."""
    with steps.failures_scrubbed(steps.dsn_secrets(database.dsn)):
        with database.open_connection() as conn:
            result = freshness.check_freshness(conn, datetime.now(UTC))
    limit_hours = result.limit.total_seconds() / 3600
    age_hours = None if result.age is None else result.age.total_seconds() / 3600
    return dg.AssetCheckResult(
        passed=result.fresh,
        severity=dg.AssetCheckSeverity.ERROR,
        description=(
            "No hotspots in core.hotspot."
            if result.newest is None
            else f"Newest hotspot is {age_hours:.1f} hours old, limit {limit_hours:g}."
        ),
        metadata={
            "newest": "none" if result.newest is None else result.newest.isoformat(),
            "age_hours": "none" if age_hours is None else round(age_hours, 2),
            "limit_hours": limit_hours,
        },
    )


def build_s19_checks() -> list[dg.AssetChecksDefinition]:
    """One asset check per declared S19 check; raise on a check with no asset."""
    declared = checks.load_checks()
    unmapped = sorted(c.name for c in declared if c.name not in CHECK_ASSETS)
    if unmapped:
        raise ValueError(
            f"checks.toml declares checks with no asset in CHECK_ASSETS: {unmapped}"
        )
    return [_build_check(c, CHECK_ASSETS[c.name]) for c in declared]


ALL_CHECKS: list[dg.AssetChecksDefinition] = [*build_s19_checks(), hotspot_freshness]


@dg.asset_check(
    asset=HOTSPOTS,
    name="nrt_overdue",
    description=(
        "Sensor-days more than 7 months old are still NRT although the SP range "
        "now covers them."
    ),
    blocking=False,
    partitions_def=DAILY,
)
def nrt_overdue(
    database: Database,
    firms_key: FirmsKey,
    paths: DataPaths,
    opener: dg.ResourceParam[Opener | None],
) -> dg.AssetCheckResult:
    """Count NRT slices that should long since have been replaced by SP.

    Advisory and outside `ALL_CHECKS`; it rides on `hotspots`, so it runs
    wherever the daily and SP catch-up jobs run.
    """
    with steps.failures_scrubbed([firms_key.map_key, *steps.dsn_secrets(database.dsn)]):
        availability = firms.availability(
            firms_key.map_key, opener, paths.get_paths().interim / "firms"
        )
        with database.open_connection() as conn:
            count = catchup.nrt_overdue_count(
                conn, availability, steps.AREA_KEY, datetime.now(UTC).date()
            )
    return dg.AssetCheckResult(
        passed=count == 0,
        severity=dg.AssetCheckSeverity.WARN,
        description=(
            "No NRT sensor-days older than 7 months are covered by SP."
            if count == 0
            else f"{count} NRT sensor-days older than 7 months are covered by SP."
        ),
        metadata={"count": count},
    )


SP_CHECKS: list[dg.AssetChecksDefinition] = [nrt_overdue]
