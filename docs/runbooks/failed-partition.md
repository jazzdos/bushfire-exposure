# Diagnose and repair a failed daily partition

## When to use

A Discord `run_failure_alert` message names a run of job `daily_assets`, or the Dagster UI shows a run of that job in FAILURE. The job holds the assets `firms_raw`, `hotspots` and `exposure_daily` and their checks. For a message from another source, start at [alerts](alerts.md).

## Before you start

- Reading the Dagster UI, the run logs and the database is read-only and can be done at any time outside the no-touch windows below. Anything that changes luminosity follows these rules, listed in [the architecture rules](../architecture.md#rules).
- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z.
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer.
- A ship is a one-shot action: do it once, record it in `docs/ops-log.md` and do not repeat it. If a step fails, stop and report. Do not retry blindly.
- `daily_refresh` (cron `17 2 * * *`, UTC) requests the five previous UTC dates on each tick, oldest first. A partition dated P is requested by the ticks of P+1 to P+5, so a failing partition is retried on five consecutive ticks. The tick of P+6 is the first that does not cover it. For 2026-12-04 the ticks ran from 2026-12-05 to 2026-12-09, and 2026-12-10 was the first that did not.
- The blocking checks `srid_not_9473` and `buildings_exposed_above_poa_buildings` stop the assets downstream of them, so a failed check can look like a skipped `exposure_daily`.
- There is no manual single-partition run in the records. The repair is a fix on main that reaches luminosity before a tick that still covers the partition.

## Steps

1. Identify the run. The alert carries the job, partition, failed steps and run id, and no error text. Open the run in the Dagster UI runs page by run id and note the failed step.
2. Read the step error in the run page. The error text is scrubbed by `steps.failures_scrubbed`, so the original exception name can be hidden behind `Failure`. If the text is not enough, read the code container log for the time of the run, read-only. The WARNING lines of the loader are in that log and not in the Dagster event log ([ops-log](../ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded)).
3. Classify the failure.
   - Data problem in a landed file. The cause is in the file under `raw/firms_*/<stamp>/` on the data root. On 2026-12-07 two FIRMS rows shared a `hotspot_id` with different values ([the failure record](../ops-log.md#2026-12-07-daily-hotspots-failure-for-partition-2026-12-04), [walkthrough 62](../walkthroughs/62-hotspots-partition-failure.md)).
   - Code or SQL bug in the release that ran.
   - Infrastructure, such as the database or the network.
4. Repair. The record shows one path: fix the code on main, ship it once with [ship](ship.md) inside 04:30Z to 15:00Z, and let the next `daily_refresh` tick that still covers the partition reload it. The 2026-12-04 partition was repaired this way. The fix was shipped on 2026-12-07 and the 2026-12-08 tick loaded it ([walkthrough 63](../walkthroughs/63-hotspots-fix-shipped.md)).
   - Latest ship day for a partition P is P+4, so that the tick of P+5 runs the new code. Ship on P+5 or later and the partition is out of the window.
   - A partition older than five days has no repair in the records. Stop and ask Jarrod for a decision.
   - A fix that changes the loader rule for same-id rows needs Jarrod's approval first. The current rule is [ADR 0006](../decisions/0006-same-id-hotspot-conflict-rule.md): keep the higher `confidence_pct`, then the higher `frp`, then the first seen. The count of discarded rows is `conflicts_resolved` in the `loaded` run counts.
5. Do not start a run by hand and do not edit database rows.

## Check it worked

Record the readings in `docs/ops-log.md` the way the 2026-12-08 section does. Replace `<date>` with the partition date.

- The run for the partition on the covering tick is SUCCESS, with all 11 steps SUCCESS. Filter the runs list on the tag `fire_exposure/tick_date=<tick date>`.
- `core.hotspot_slice` has one slice per sensor for the date (3 on 2026-12-04):

  ```
  ssh luminosity "docker exec -e PGOPTIONS=-cdefault_transaction_read_only=on \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) psql -U postgres -d exposure -Atc \"select count(*) from core.hotspot_slice where utc_date = '<date>'\""
  ```

- `mart.exposure_daily` has rows for the date (94 on 2026-12-04):

  ```
  ssh luminosity "docker exec -e PGOPTIONS=-cdefault_transaction_read_only=on \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) psql -U postgres -d exposure -Atc \"select count(*) from mart.exposure_daily where utc_date = '<date>'\""
  ```

- The `site_after_daily` sensor then requests one `site_job` run with run key `site:<tick date>`, and it is SUCCESS.
- No new run of `daily_assets` is in FAILURE.

## Undo

A loader fix is undone by shipping the previous commit, see [rollback](rollback.md) and [ship](ship.md). That brings the failure back while the partition is still in the five-day window.

## Last exercised

2026-12-08. The failure is in [Daily hotspots failure for partition 2026-12-04](../ops-log.md#2026-12-07-daily-hotspots-failure-for-partition-2026-12-04) and the repair is in [Hotspots conflict fix shipped and 2026-12-04 loaded](../ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded).
