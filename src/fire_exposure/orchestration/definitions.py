"""Dagster definitions: five assets, eight asset checks, three jobs, three
schedules and two sensors.

The asset checks sit on `hotspots` and `exposure_daily`; the daily job selects
them with its assets. The SP catch-up job reuses the daily assets; its schedule
requests the dates whose NRT data SP now covers. The schedules and sensors ship
stopped; a later story turns them on.
"""

from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import dagster as dg

from fire_exposure import budget, catchup
from fire_exposure.orchestration import alerts, steps
from fire_exposure.orchestration.asset_checks import ALL_CHECKS, DAILY, SP_CHECKS
from fire_exposure.orchestration.resources import (
    Alerts,
    Database,
    DataPaths,
    FirmsKey,
    Opener,
)


class DownloadConfig(dg.Config):
    """Run config for the downloads that have a size gate."""

    yes: bool = False
    threshold_mb: float = budget.DEFAULT_THRESHOLD_MB


def _secrets(database: Database, firms_key: FirmsKey | None = None) -> list[str]:
    found = steps.dsn_secrets(database.dsn)
    if firms_key is not None and firms_key.map_key:
        return [firms_key.map_key, *found]
    return found


@dg.asset
def abs_layers(
    context: dg.AssetExecutionContext,
    config: DownloadConfig,
    database: Database,
    paths: DataPaths,
    opener: dg.ResourceParam[Opener | None],
) -> dg.MaterializeResult[None]:
    """ABS mesh blocks, Postal Areas and dwelling counts for WA."""
    with steps.failures_scrubbed(_secrets(database)):
        report, result = steps.refresh_abs(
            database.dsn,
            paths=paths.get_paths(),
            opener=opener,
            yes=config.yes,
            threshold_mb=config.threshold_mb,
        )
        context.log.info(report)
        return dg.MaterializeResult(
            metadata={
                "action": result.action,
                "mesh_blocks": result.mesh_blocks,
                "postal_areas_loaded": result.postal_areas_loaded,
            }
        )


@dg.asset
def osm_buildings(
    context: dg.AssetExecutionContext,
    config: DownloadConfig,
    database: Database,
    paths: DataPaths,
    opener: dg.ResourceParam[Opener | None],
) -> dg.MaterializeResult[None]:
    """OSM buildings for WA, loaded as a new building version."""
    with steps.failures_scrubbed(_secrets(database)):
        report, name, result = steps.refresh_osm(
            database.dsn,
            paths=paths.get_paths(),
            opener=opener,
            yes=config.yes,
            threshold_mb=config.threshold_mb,
        )
        context.log.info(report)
        return dg.MaterializeResult(
            metadata={
                "extract": name,
                "action": result.action,
                "building_version_id": result.version_id,
                "buildings": result.row_count,
            }
        )


@dg.asset(partitions_def=DAILY)
def firms_raw(
    context: dg.AssetExecutionContext,
    database: Database,
    firms_key: FirmsKey,
    paths: DataPaths,
    opener: dg.ResourceParam[Opener | None],
) -> dg.MaterializeResult[None]:
    """One UTC day of FIRMS bodies, landed under the raw tree."""
    day = date.fromisoformat(context.partition_key)
    with steps.failures_scrubbed(_secrets(database, firms_key)):
        with (
            database.open_connection() as conn,
            steps.tracked_run(
                conn,
                kind=steps.run_kind(context.run.tags),
                day=day,
                dagster_run_id=context.run.run_id,
            ) as run,
        ):
            steps.fetch_firms(
                conn,
                run,
                day,
                key=firms_key.map_key,
                opener=opener,
                paths=paths.get_paths(),
            )
        return dg.MaterializeResult(
            metadata={
                "meta_run_id": run.run_id,
                "fetched": dg.MetadataValue.json(run.counts.get("fetched", {})),
                "unavailable": dg.MetadataValue.json(run.counts.get("unavailable", {})),
            }
        )


@dg.asset(partitions_def=DAILY, deps=[firms_raw])
def hotspots(
    context: dg.AssetExecutionContext,
    database: Database,
    paths: DataPaths,
) -> dg.MaterializeResult[None]:
    """One UTC day of hotspots, replacing each sensor-day slice."""
    day = date.fromisoformat(context.partition_key)
    with steps.failures_scrubbed(_secrets(database)):
        with (
            database.open_connection() as conn,
            steps.tracked_run(
                conn,
                kind=steps.run_kind(context.run.tags),
                day=day,
                dagster_run_id=context.run.run_id,
            ) as run,
        ):
            steps.load_hotspots(
                conn, run, day, paths=paths.get_paths(), dsn=database.dsn
            )
        return dg.MaterializeResult(
            metadata={
                "meta_run_id": run.run_id,
                "loaded": dg.MetadataValue.json(run.counts.get("loaded", {})),
                "unlanded": dg.MetadataValue.json(run.counts.get("unlanded", {})),
            }
        )


@dg.asset(partitions_def=DAILY, deps=[hotspots, abs_layers, osm_buildings])
def exposure_daily(
    context: dg.AssetExecutionContext,
    database: Database,
) -> dg.MaterializeResult[None]:
    """One UTC day of building exposure by postcode and distance band."""
    day = date.fromisoformat(context.partition_key)
    with steps.failures_scrubbed(_secrets(database)):
        with (
            database.open_connection() as conn,
            steps.tracked_run(
                conn,
                kind=steps.run_kind(context.run.tags),
                day=day,
                dagster_run_id=context.run.run_id,
            ) as run,
        ):
            result = steps.compute_daily(conn, run, day)
        metadata: dict[str, Any] = {
            "meta_run_id": run.run_id,
            "rows_written": result.rows_written,
            "building_version_id": result.building_version_id,
            "unassigned_buildings_exposed": dg.MetadataValue.json(
                result.unassigned_buildings_exposed
            ),
        }
        if result.history_version_no is not None:
            metadata["history_version_no"] = result.history_version_no
        return dg.MaterializeResult(metadata=metadata)


ALL_ASSETS = [abs_layers, osm_buildings, firms_raw, hotspots, exposure_daily]

# Dagster infers the job's partitioning from the selected assets.
daily_job = dg.define_asset_job(
    "daily_assets", selection=[firms_raw, hotspots, exposure_daily]
)
osm_job = dg.define_asset_job("osm_buildings_job", selection=[osm_buildings])
sp_catchup_job = dg.define_asset_job(
    "sp_catchup_assets", selection=[firms_raw, hotspots, exposure_daily]
)

DAILY_LOOKBACK = 5


@dg.schedule(
    name="daily_refresh",
    cron_schedule="17 2 * * *",
    execution_timezone="UTC",
    job=daily_job,
)
def daily_refresh(context: dg.ScheduleEvaluationContext) -> Iterator[dg.RunRequest]:
    """Request the five previous UTC dates, oldest first, so late data is picked up."""
    tick = context.scheduled_execution_time or datetime.now(UTC)
    today = tick.astimezone(UTC).date()
    for back in range(DAILY_LOOKBACK, 0, -1):
        key = (today - timedelta(days=back)).isoformat()
        yield dg.RunRequest(run_key=f"{key}@{today.isoformat()}", partition_key=key)


@dg.schedule(
    name="sp_catchup",
    cron_schedule="23 4 * * 0",
    execution_timezone="UTC",
    job=sp_catchup_job,
)
def sp_catchup(
    context: dg.ScheduleEvaluationContext,
    database: Database,
    firms_key: FirmsKey,
    paths: DataPaths,
    opener: dg.ResourceParam[Opener | None],
) -> Iterator[dg.RunRequest]:
    """Request the oldest dates whose NRT slices SP now covers, at most 60.

    The run key carries the tick date, so a date that is still due is requested
    again the next Sunday. The partition run routes to SP inside `fetch_firms`.
    """
    tick = context.scheduled_execution_time or datetime.now(UTC)
    today = tick.astimezone(UTC).date()
    with steps.failures_scrubbed(_secrets(database, firms_key)):
        due = steps.sp_due_dates(
            database.dsn,
            key=firms_key.map_key,
            opener=opener,
            paths=paths.get_paths(),
        )[: catchup.SP_CATCHUP_MAX_DATES]
    for day in due:
        yield dg.RunRequest(
            run_key=f"sp:{day.isoformat()}@{today.isoformat()}",
            partition_key=day.isoformat(),
        )


# A ceiling above the roughly 1 GB extract, not an override of the gate.
OSM_MONTHLY_THRESHOLD_MB = 1500.0

osm_monthly = dg.ScheduleDefinition(
    name="osm_monthly",
    job=osm_job,
    cron_schedule="41 3 3 * *",
    execution_timezone="UTC",
    run_config=dg.RunConfig(
        ops={"osm_buildings": DownloadConfig(threshold_mb=OSM_MONTHLY_THRESHOLD_MB)}
    ),
)

RESOURCES: dict[str, Any] = {
    "database": Database(dsn=dg.EnvVar("FIRE_EXPOSURE_DSN")),
    "firms_key": FirmsKey(map_key=dg.EnvVar("FIRMS_MAP_KEY")),
    "alerts": Alerts(
        webhook_url=dg.EnvVar("DISCORD_WEBHOOK_URL"),
        kuma_push_url=dg.EnvVar("KUMA_PUSH_URL"),
    ),
    "paths": DataPaths(),
    "opener": dg.ResourceDefinition.none_resource(
        description="None selects the real urllib opener, as the CLI does."
    ),
}

defs = dg.Definitions(
    assets=ALL_ASSETS,
    asset_checks=[*ALL_CHECKS, *SP_CHECKS],
    jobs=[daily_job, osm_job, sp_catchup_job],
    schedules=[daily_refresh, osm_monthly, sp_catchup],
    sensors=[alerts.run_failure_alert, alerts.kuma_heartbeat],
    resources=RESOURCES,
)
