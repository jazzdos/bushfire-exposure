---
id: st-a4a6
title: Backfill the 2020-21 WA season from FIRMS SP
type: chore
epic: st-1380
priority: P1
complexity: hard
depends_on: [st-83f8, st-5424, st-38b3]
touches: [docs/ops-log.md, docs/walkthroughs/27-backfill.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-22
---
## Description

Launch a Dagster backfill of the 365 partitions from 2020-07-01 to 2021-06-30. The sensors in range are VIIRS S-NPP SP, VIIRS NOAA-20 SP and MODIS SP (Terra and Aqua); NOAA-21 SP starts 2023-03-01, so `sensors_for` leaves it out. That is 1095 FIRMS calls costing about 1825 transactions (365 days × (2 + 2 + 1), using the cost formula in epic E1), plus one availability call per UTC day. Run it under the S24a run queue limit of two concurrent runs, which keeps use far below 5000 transactions per 10 minutes. Read `/mapserver/mapkey_status/` before, during and after and record the peak. Monitor without interrupting other luminosity jobs. Record duration, call count, transactions and failures in the ops-log.

## Acceptance Criteria

- [ ] The backfill finishes with every partition succeeded; status and duration are in the ops-log entry.
- [ ] `core.hotspot_slice` has an SP row for every date in range for VIIRS S-NPP, NOAA-20 and MODIS, and no NOAA-21 row.
- [ ] The ops-log entry records the peak `mapkey_status` transaction count seen during the backfill.
- [ ] For the Postal Area containing the Wooroloo townsite (31.80 S, 116.31 E, found by spatial lookup), `buildings_exposed` at 1 km is above 0 on at least one UTC date from 2021-01-31 to 2021-02-06.
- [ ] Re-materializing three random partitions in range leaves mart checksums unchanged.
- [ ] `fire-exposure check` reports no blocking failure for any date in range.
- [ ] `docs/walkthroughs/27-backfill.md` exists with the four walkthrough headings.

## Implementation Plan

# st-a4a6 Backfill the 2020-21 WA season from FIRMS SP: execution plan

This story is a live load. No code, SQL, deploy file, story file or scan script changes. The only tracked changes are a new section in `docs/ops-log.md` and the new file `docs/walkthroughs/27-backfill.md`. The work runs in two segments with an orchestrator poll between them:
- Batch 1 does the preflight, takes the mapkey baseline, starts the samplers, times the dense partition, launches the main backfill, watches the first partitions and returns an ETA.
- The orchestrator then polls cheaply.
- Batch 2 checks the final state, re-materializes 3 dates, runs the checks, writes the docs and runs the scans.

## Findings verified at planning time (2026-11-22, about 13:20Z)

1. **Branch.** `story/st-a4a6` (f39d535) is an ancestor of main b9c5c24 and 3 commits behind (st-5424 code, its ops-log section, walkthrough 44 and test, board). `git merge --ff-only main` in the worktree creates no commit and avoids an end-of-file conflict in `docs/ops-log.md`. Batch 1 step 0 does this fast-forward and batch 2 repeats the check. The review base for this story is therefore b9c5c24, not f39d535.
2. **NOAA-21 (the story text is inaccurate).** `sensors_for('wa', d)` in `src/fire_exposure/sources/firms.py` returns VIIRS_SNPP, VIIRS_NOAA20, VIIRS_NOAA21 and MODIS for every date in range, because `src/fire_exposure/areas.toml` gives VIIRS_NOAA21 no first date. The outcome the AC wants still holds, through a different mechanism:
   - `route()` returns None because the FIRMS availability table lists VIIRS_NOAA21_SP from 2023-03-01 and VIIRS_NOAA21_NRT from 2024-01-17.
   - `fetch_firms` in `src/fire_exposure/orchestration/steps.py` records the sensor under `counts.unavailable` and sends no request.
   - `_load` in `src/fire_exposure/cli/hotspots.py` records it as `unlanded` and writes no slice.
   - The docs must describe this mechanism accurately.
3. **Availability cache** (`interim/firms/data_availability_2026-11-22.csv`):

   | Source | From | To |
   | --- | --- | --- |
   | MODIS_SP | 2000-11-01 | 2026-08-31 |
   | VIIRS_NOAA20_SP | 2018-04-01 | 2026-08-31 |
   | VIIRS_SNPP_SP | 2012-01-20 | 2026-08-31 |
   | VIIRS_NOAA21_SP | 2023-03-01 | 2026-08-31 |
   | VIIRS_NOAA21_NRT | 2024-01-17 | 2026-11-22 |

   S-NPP, NOAA-20 and MODIS route to SP for the whole range, so there are 3 calls per date.
4. **Cost.** `transaction_cost` on the wa bbox (112.5, -35.5, 129.1, -13.5) gives 1 tile. VIIRS costs 2 and MODIS costs 1 (0.5 rounded up), so each date costs 5.
   - Expected calls: about 3 x 369 = 1107. That is 365 main, 1 timing, 3 re-materialized, plus any retries.
   - Expected transactions: about 1845, plus 25 for the 02:17Z daily tick (5 NRT dates x 5).
   - Availability: about 1 GET per new wall-clock UTC day (cached in `interim/firms`).
   - The rolling 10-minute peak should be in the tens, far below the limit of 5000.
   - Bytes are estimated from `meta.fetch_log` after the first partitions. The guess is 0.3 to 1 GB in total, all on luminosity, with 2.3 TB free.
5. **Queue** (`deploy/dagster.yaml`): QueuedRunCoordinator with `max_concurrent_runs` 2 and a `dagster/partition` limit of 1 per value.
   - `dagster job backfill` creates every run as QUEUED and marks the bulk action COMPLETED straight away. Progress therefore comes from `runs` plus `run_tags`, not `bulk_actions`.
   - `--to` is inclusive (`validate_partition_slice` returns index + 1).
   - Tagging the backfill runs `dagster/priority` = -1 lets the 5 runs of the daily tick go first.
6. **Cancelling runs.** No `dagster run terminate` CLI exists. Cancel through the GraphQL `terminateRuns` mutation (SAFE_TERMINATE) on `http://dagster-webserver:3000/graphql`. QUEUED runs are cancelled from the queue; started runs get a gRPC cancel from DefaultRunLauncher. A transform statement can outlive its run, so orphan backends are cancelled with `pg_cancel_backend` only when they match a cancelled run.
7. **Schedules and timers.**
   - `daily_refresh` (cron `17 2 * * *` UTC, DAILY_LOOKBACK 5) queues 5 runs, 2026-11-18 to 22, at 2026-11-23T02:17Z.
   - The backup timer runs at 02:30 AEDT (15:30Z): `pg_dump -Fc -n meta -n core -n mart` inside postgis.
   - Neither is stopped. Their outcomes are recorded.
8. **Checksum.** The definition is `_HISTORY_HASH_SQL` in `src/fire_exposure/exposure.py`: sha256 over the key's `mart.exposure_daily` rows. `append_history` adds a version only when the hash changes.
9. **Wooroloo.** The point (116.31 E, 31.80 S), transformed from 4326 to 9473 and tested with ST_Covers against `ref.postal_area`, falls in POA 6558.
10. **Seeded dates.** `random.Random(20261122).sample(days, 3)` over the 365 dates gives 2020-10-30, 2021-03-16 and 2021-04-18.
11. **Spotting exposure statements.** psycopg binds on the server, so `pg_stat_activity` shows `$n` placeholders. The transform text begins with `-- Buildings exposed to active fire`, which identifies exposure statements.
12. **`fire-exposure check`** (`src/fire_exposure/cli/check.py`) runs read-only SQL with no alerts. Exit codes: 0 clean, 3 blocking, 4 advisory only, 1 error, 2 usage.
13. **Alerts and asset checks.**
    - `run_failure_alert` posts to Discord on any failed run.
    - Only `srid_not_9473` and `buildings_exposed_above_poa_buildings` are blocking asset checks.
    - `hotspot_freshness` will fail on old partitions without failing the runs.

## Files

- Changed in batch 2:
  - `docs/ops-log.md`: new section appended after "2026-11-22 Exposure plan for a newly loaded date". The st-5424 entry is not edited.
  - `docs/walkthroughs/27-backfill.md`: new file with H2 What changed, Why, How to check, Likely questions.
- Read only: `src/fire_exposure/sources/firms.py`, `src/fire_exposure/areas.toml`, `src/fire_exposure/orchestration/{definitions,steps,asset_checks}.py`, `src/fire_exposure/exposure.py`, `src/fire_exposure/sql/transforms/exposure_daily.sql`, `src/fire_exposure/sql/migrations/{0801,1001,1101,1301,1601,1801}_*.sql`, `src/fire_exposure/cli/{check,hotspots}.py`, `deploy/dagster.yaml`, `deploy/compose.yaml`, `deploy/backup/backup.sh`, `docs/walkthroughs/25-first-load.md`.
- Not changed: `src/**`, `deploy/**`, `stories/**`, `scripts/scan-identity`, and the exposure SQL.
- Evidence on luminosity, not tracked: `~/projects/fire-exposure/load-checks/st-a4a6/`, holding helper scripts, `ids.env`, `evidence.md`, `mapkey.log`, `stats.log`, `checks/` and the EXPLAIN and digest outputs.

## Steps

### Batch 1: preflight, timing, launch and first partitions

1. Fast-forward the worktree to main (guarded, no commit).
2. Run the read-only preflight:
   - 4 containers up, postgis and code healthy.
   - The deployed module has `analyze_hotspots`.
   - Routing and costs per finding 2.
   - No in-flight Dagster runs and schedule states unchanged.
   - Baseline counts, disk and memory.
3. Write the helper scripts to the evidence directory. Validate the GraphQL `terminateRuns` mutation against a zero UUID.
4. Read mapkey_status once for the baseline. Start the mapkey sampler (60 s, transaction fields only, 48 h cap) and the docker stats sampler (15 s, our 4 containers only), each under `setsid nohup` with a pid file.
5. Run 2021-02-02 as its own backfill, without a priority tag. Record:
   - per-sensor slice rows and the hotspot total
   - step durations (fetch, load, exposure)
   - `last_analyze`, which proves the st-5424 fix ran
   - bytes
   - an EXPLAIN (plan only) showing whether the `exposed` part probes `hotspot_geom_gist` or a building partition index

   If the exposure step takes over 1800 s, stop and do not launch the main backfill.
6. Launch the main backfill: `--from 2020-07-01 --to 2021-06-30 --tags {"dagster/priority":"-1"}`, from the daemon container (or the webserver container if the daemon is above 250 MiB). It covers 365 partitions, including 2021-02-02 again. That rerun measures the same date with about 220 dates loaded and re-tests the unchanged-history path. Verify that 365 runs exist and carry priority -1.
7. Watch until at least 12 partitions succeed. Report:
   - the per-partition table
   - the regression slope
   - the projected total and ETA
   - the byte estimate
   - memory so far
   - the exact poll commands

   Apply the stop rule now. If nothing trips, return with the backfill running.

### Orchestrator, between batches (read only)

The orchestrator polls `poll.sql` about every 15 to 30 minutes with `-v bid=<MAIN_BID>`. It covers the latest run per partition for daily_assets over the range. The output columns are active, success, failed, partitions_seen, elapsed_s, median_last10_s, slope_s_per_day and projected_total_s. `projected_total_s` is elapsed time plus the sum over remaining partitions of a linear fit (intercept + slope x day index) divided by 2; it is computed only once 10 or more partitions have succeeded. The orchestrator also polls `exposure_age.sql`, which returns the oldest active transform statement in seconds and the number of such statements.

```
ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d dagster -At -F , -v bid=<MAIN_BID> < ~/projects/fire-exposure/load-checks/st-a4a6/poll.sql'
ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At -F , < ~/projects/fire-exposure/load-checks/st-a4a6/exposure_age.sql'
```

Launch batch 2 when any of these holds:
- active = 0
- failed > 0
- oldest exposure statement > 1800 s
- projected_total_s > 86400 on two consecutive polls at least 10 minutes apart

While the backfill runs, do not ship to luminosity or run `deploy/ship.sh` from any loop (other loops have st-694b and st-deb5 ready). A stack restart would kill in-flight runs.

### Batch 2: finish, verify and document

8. Load the ids from `ids.env` and re-check the fast-forward. Decide the path from the poll:
   - **A:** active = 0 and failed = 0. Verify the load.
   - **B:** failed > 0. Triage with redacted error classes. Retry transient failures once with a `--partitions` backfill. A deterministic defect leads to the stop procedure and needsHumanInput.
   - **C:** a stop condition holds. Run the stop procedure and return needsHumanInput.
   - **D:** still running with no stop condition. Report waiting.
9. Final status:
   - The latest run per partition is SUCCESS for all 365.
   - Main wall duration.
   - Per-month table of run and exposure step durations.
   - The 10 slowest partitions.
   - The 2021-02-02 timing run against its rerun.
   - meta.run statuses.
10. Coverage:
    - SNPP, NOAA20 and MODIS SP slices = 365 each.
    - 0 NOAA21 slices and 0 NOAA21 hotspots in range.
    - 0 dates missing one of the three.
    - `mart.exposure_computed` = 365.
    - History versions per date.
11. FIRMS cost from `meta.fetch_log` joined to `meta.run` (calls, bytes and transactions per source), the availability GETs and the raw size.
12. Wooroloo: POA 6558, `mart.exposure_current` at radius 1000 for 2021-01-31 to 2021-02-06. At least one row must have `buildings_exposed` > 0.
13. Re-materialize the 3 seeded dates through a Dagster backfill. Take `_HISTORY_HASH_SQL` digests per date, plus a combined digest over all 365, before and after. Per-date digests, the combined digest, history version counts and slice `loaded_at` must all be unchanged.
14. Run `fire-exposure check` for all 365 dates under `setsid nohup`. Every exit code must be 0 or 4. Count the advisory checks.
15. Take the final mapkey reading and stop the samplers. Record:
    - mapkey peak and time
    - memory and CPU peaks against mem_limit and 80% (postgis 2048/1638 MiB, code 6144/4915, webserver 512/410, daemon 512/410)
    - the daily tick and backup outcomes
    - disk, postgis data dir and database sizes
    - OOMKilled and RestartCount

    Anything over 80% is reported as discovered work, which the orchestrator files.
16. Write the ops-log section and walkthrough 27. Run `scripts/scan-identity` (baseline lines only) and the privacy greps.

## Stop rule and stop procedure (batches 1 and 2)

**Stop when either holds:**
- Any single exposure step or statement runs longer than 1800 s.
- `projected_total_s` exceeds 86400 with 10 or more partitions succeeded (batch 2 confirms with one more poll).

**Procedure:**
1. Cancel our backfill's QUEUED runs through GraphQL, then its NOT_STARTED, STARTING and STARTED runs.
2. Wait until none is active.
3. `pg_cancel_backend` only orphaned transform backends, defined as backends not within 10 s after the exposure STEP_START of a still-live run.
4. Leave meta.run rows, schedules and daily runs alone. Stop the samplers.
5. Return needsHumanInput with:
   - the durations table
   - a plan-only EXPLAIN of the slowest date
   - the candidate fix: drive the `exposed` CTE from the date's passing hotspots and probe `ref.building_v<version>_geom_idx`, or run spike st-694b first

   No SQL is changed in this story.

## What each check proves (acceptance criteria)

- **Every partition succeeds; status and duration are in the ops-log.** The latest-per-partition query shows SUCCESS = 365. The ops-log carries the backfill table, a per-month duration table and the 10 slowest partitions. Per-partition rows come from `steps.sql`, which is quoted in the Queries block.
- **SP coverage, no NOAA-21.** The slice coverage table shows 365 per sensor for SNPP, NOAA20 and MODIS SP. The completeness query returns 0 gaps. The NOAA21 counts in `core.hotspot_slice` and `core.hotspot` are 0.
- **Peak mapkey_status.** The maximum `current_transactions` in `mapkey.log` over the whole window, with its UTC time, plus the before and after readings.
- **Wooroloo.** The ST_Covers lookup gives 6558, and `mart.exposure_current` at radius 1000 has `buildings_exposed` > 0 on at least one date from 2021-01-31 to 2021-02-06.
- **Re-materialization.** Identical `_HISTORY_HASH_SQL` digests before and after for the 3 seeded dates, an identical combined 365-date digest, and no new history version.
- **Checks.** `checks/summary.txt` has 365 dates with exit codes only 0 or 4 (no 3, no 1).
- **Walkthrough.** `grep '^## ' docs/walkthroughs/27-backfill.md` shows the four headings in order.
- **Privacy.** `scripts/scan-identity` prints only the baseline lines in stories/st-445e and stories/st-6527. The greps for IPv4, absolute home paths, `@`, em dash and 32-hex words return nothing for the new doc text.

## Risks

- **Exposure growth.** Handled by the dense timing run, per-partition tracking and the linear-fit projection with the stop rule. The first partitions (July, northern dry season) are a realistic stress test.
- **Secrets.**
  - The MAP_KEY is read only inside the code container by the helper scripts. The sampler prints only fields named `transaction*`.
  - Error evidence is pulled with a redacting query (32-hex strings, `MAP_KEY=` and `/csv/<key>/` are replaced).
  - Never run `docker inspect` without `-f`, `docker compose config`, or env dumps.
- **Shared host.** Only the 4 fire-exposure containers are touched. No restarts, prune, `down`, `--remove-orphans` or `ship.sh`. susanna is untouched.
- **Clock.** The host is on AEDT, so everything uses `date -u` and explicit UTC.
- **Contention with the daily tick and backup.** Priority -1 lets the daily runs go first. The backup only takes AccessShare locks. Both outcomes are recorded.

## Implementation Notes

- 2026-11-22T12:02:31.816Z: 2026-11-22: waits on st-5424. In st-83f8 the exposure step for a freshly loaded date ran 40 to 44 min for about 2400 to 3600 passing hotspots, against about 2 min once core.hotspot was analyzed, because the transform is planned before autovacuum analyzes the new date. This backfill loads 365 new dates into a table that grows past the 10% autoanalyze threshold, so most dates would take the slow plan, and peak fire days would take hours each. Planner note for the next attempt: after st-5424 ships, time one dense partition (for example 2021-02-02) before launching all 365, because the indexed plan probes hotspot_geom_gist across every loaded date and its cost may grow as the season accumulates; ANALYZE does not fix that.
- 2026-11-22T15:18:54.409Z: Attempt 2 (2026-11-22) stopped by the plan's 24 h rule. Timing backfill jfqimhwv (2021-02-02, 13:43Z) succeeded: 3 SP slices, no NOAA-21 slice, 533 hotspots, exposure step 229 s, ANALYZE ran after the slice commit. Main backfill bxptqylm (2020-07-01 to 2021-06-30, 13:51Z, priority -1 on 365 runs) had 13 partitions succeeded and 0 failed when its 350 queued runs were cancelled at 15:15Z with SAFE_TERMINATE; the 2 started runs were left to finish. Exposure steps ran 516 to 963 s for 2020-07 dates at 2 concurrent runs (about 1 s per passing hotspot), so the realistic total was 35 to 90 h. The poll projection (about 11000 s) was wrong because a negative slope was clamped. The plan-only EXPLAIN shows an unindexed Nested Loop Semi Join over every building and radius even with fresh statistics; that is filed as st-38b3, and this story now depends on it. mapkey before reading: current_transactions=0, limit 5000 per 10 min. Memory peaks so far, all under 80 percent: postgis 455, code 943, webserver 130, daemon 225 MiB. Bytes: about 21 MB for 365 dates. Evidence stays in the st-a4a6 load-checks directory on luminosity (evidence.md, ids.env, steps-main-stopped.txt, explain-2021-02-02.txt, helper scripts). Next attempt: after st-38b3 ships, relaunch the full range; dates already loaded rerun idempotently, and an unchanged history version count also checks the rewrite. Restart both samplers, which stop after 48 h, and keep the mapkey peak across both attempts. Treat watch.sh exit 4 as advisory on dense dates.
- 2026-11-22T15:41:06.666Z: Drained 2026-11-22 15:40:51Z: backfill bxptqylm ended with 15 partitions succeeded (2020-07-01 to 2020-07-15), 350 cancelled and 0 active. Exposure steps ran 516 to 1514 s; 2020-07-15 was the slowest. Peak mapkey current_transactions was 18, at 13:51:26Z, against a limit of 5000 per 10 min. Samplers were stopped at 15:40Z. The full table is in steps-main-stopped.txt in the st-a4a6 load-checks directory on luminosity. The ship freeze is lifted.

## Questions
