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

# st-a4a6 Backfill the 2020-21 WA season from FIRMS SP: execution plan (attempt 3)

This story is a live load on luminosity. It changes no code, SQL, deploy file, test, story file or scan script. The only tracked changes are:
- a new section at the end of `docs/ops-log.md`
- a new file `docs/walkthroughs/27-backfill.md`

Both are written and committed in batch 2. The work runs in two segments with cheap orchestrator polls between them.

## Findings verified at planning time (2026-11-22, about 17:41Z)

1. **Branch.** The worktree `~/Documents/bushfire-exposure/.worktrees/st-a4a6` is on `story/st-a4a6` at 32287f6, which equals main, and is clean. The review base is 32287f6. Both batches fast-forward to main if it moved, with no commit.
2. **Live state.** Main 32287f6 was shipped at about 17:29Z, and the 4 containers have been up since then (postgis and code healthy). Dagster has no QUEUED or STARTED run. The latest bulk actions are `stmibsxt` (17:33:54Z), `bxptqylm`, `jfqimhwv` and `pmmeunwq`, all COMPLETED. `/mnt/data` has 2.3T free (70% used).
3. **Deployed transform.** `src/fire_exposure/sql/transforms/exposure_daily.sql` has `passing_set AS MATERIALIZED` and `nearby AS MATERIALIZED` (st-38b3). `fire_exposure.load.hotspots.analyze_hotspots` exists (st-5424). The check run `stmibsxt` for 2021-02-02 took 63 s per run: fetch 5 s, load 2 s, exposure 15 s. Attempt 2 runs carried about 60 s of fixed overhead each (run_s minus exposure_s in `steps-main-stopped.txt`). With 2 concurrent runs that projects to about 35 to 50 s of wall clock per date, so about 3.5 to 5 h for 365 dates.
4. **NOAA-21 (the story text is inaccurate).**
   - `sensors_for('wa', d)` returns VIIRS_NOAA21 for every date, because `src/fire_exposure/areas.toml` gives it no `from`.
   - `route()` in `src/fire_exposure/sources/firms.py` returns None because the availability table starts VIIRS_NOAA21_SP on 2023-03-01 and VIIRS_NOAA21_NRT on 2024-01-17.
   - `fetch_firms` in `src/fire_exposure/orchestration/steps.py` records the sensor under `meta.run.counts.unavailable` and sends no request, so no slice is written.
   - The docs must describe this mechanism, not say that `sensors_for` leaves it out.
5. **Cost.** The WA bbox is one tile. VIIRS SP costs 2 and MODIS SP costs 1, so each date makes 3 calls costing 5 transactions.
   - Main backfill: 1095 calls and 1825 transactions.
   - Re-materialization: 9 calls and 15 transactions.
   - Availability: about 1 GET per new UTC day (cached in `interim/firms`).
   - Attempt 2 measured 874657 bytes over 15 dates, so about 21 MB for 365. That is below the 500 MB threshold.
6. **Queue** (`deploy/dagster.yaml`): `max_concurrent_runs` 2, with `dagster/partition` limited to 1 per value. `dagster job backfill` creates all 365 runs QUEUED at once and marks the bulk action COMPLETED, so progress comes from `runs` and `run_tags`. A `dagster/priority` tag of -1 lets the 5 `daily_refresh` runs (02:17Z) go first. The backup timer runs at 15:30Z, which is outside the expected window.
7. **Helpers** in `~/projects/fire-exposure/load-checks/st-a4a6/` on luminosity: `preflight.py`, `explain.py`, `mapkey_status.py`, `terminate.py`, `watch.sh`, `drain.sh`, `count.sql`, `steps.sql`, `failures.sql`, `exposure_age.sql`, the samplers `mapkey.sh` and `stats.sh` (both stopped) and `ids.env`.
   - `watch.sh`, `drain.sh` and the SQL files take a backfill id and write nothing, so attempt 3 reuses them.
   - The samplers write fixed log and pid paths, so attempt 3 runs sed-edited copies in `attempt3/`.
   - The old `poll.sql` projection clamped a negative slope and under-projected. Attempt 3 uses `attempt3/poll.sql`, which is filtered by backfill id and projects max(throughput, median) (step 2 of batch 1).
8. **Already loaded.** SP is loaded for 2020-07-01 to 2020-07-15 and for 2021-02-02, and NRT for 2026-11-17 to 2026-11-21.
   - The rerun is idempotent: an unchanged slice sha leaves the slice untouched, including `loaded_at`, and `append_history` adds a version only when `_HISTORY_HASH_SQL` changes.
   - The 15 July dates were computed with the pre-st-38b3 SQL. A new history version on any of them would mean the old and new SQL differ for that date. That is reported as discovered work.
9. **Checksum** is `_HISTORY_HASH_SQL` in `src/fire_exposure/exposure.py`. The seeded dates from `random.Random(20261122).sample(days, 3)` are 2020-10-30, 2021-03-16 and 2021-04-18 (re-verified).
10. **Wooroloo.** The point (116.31 E, 31.80 S), transformed from 4326 to 9473 with ST_Covers on `ref.postal_area`, falls in POA 6558. The batch still does the lookup itself.
11. **`fire-exposure check --date D`** (`src/fire_exposure/cli/check.py`) exits 0 when clean, 3 on a blocking failure, 4 on advisory only, 1 on error and 2 on a usage error. Its table rows are `name severity FAIL|pass n`. The blocking checks are `srid_not_9473` and `buildings_exposed_above_poa_buildings`.
12. **Privacy baseline.** `scripts/scan-identity` currently prints 5 lines (stories/st-445e line 54, stories/st-6527 lines 17 x3 and 32) and exits 1. That is the baseline. Tilde paths are not matched.

## Files

- Changed in batch 2:
  - `docs/ops-log.md`: a new section appended after "2026-11-22 Exposure transform probes the building index". No earlier entry is edited.
  - `docs/walkthroughs/27-backfill.md`: a new file, with H2 sections What changed, Why, How to check and Likely questions.
- Read only: `src/fire_exposure/sources/firms.py`, `src/fire_exposure/areas.toml`, `src/fire_exposure/orchestration/{definitions,steps,asset_checks}.py`, `src/fire_exposure/exposure.py`, `src/fire_exposure/sql/transforms/exposure_daily.sql`, `src/fire_exposure/load/hotspots.py`, `src/fire_exposure/cli/{check,hotspots}.py`, `src/fire_exposure/checks.toml`, `deploy/dagster.yaml`, `deploy/compose.yaml`, `deploy/backup/backup.sh`, and `docs/walkthroughs/{25-first-load,45-exposure-indexed-plan}.md`.
- Evidence on luminosity, not tracked: `~/projects/fire-exposure/load-checks/st-a4a6/attempt3/`. New `ATTEMPT3_*` and `REMAT_*` lines are appended to `ids.env`. Attempt-2 files are never edited.

## Batch 1: preflight, launch and first 30 partitions (task a4a6-b1-launch)

1. Fast-forward the worktree to main if it moved (guarded, no commit).
2. Run the read-only preflight:
   - 4 containers up and healthy.
   - OOMKilled and RestartCount baseline.
   - `preflight.py` routes: SNPP and NOAA20 to SP at cost 2, MODIS to SP at cost 1, NOAA21 None, 365 days each.
   - The transform markers.
   - The deployed git_sha from `meta.run`.
   - No active runs, and the schedule and sensor states.
   - Baseline counts and the max `meta.fetch_log.id`.
   - `attempt3/before-loaded.txt` (slices and history versions in range).
   - Disk and memory.
   - A plan-only EXPLAIN for 2021-02-02, which must show `building_v1_geom_idx` and no `Seq Scan on building_v1`.
   - The `stmibsxt` step times.
   - `terminate.py validate`.
3. Create `attempt3/`:
   - sampler copies with `d=` pointing at `attempt3`
   - the new `poll.sql`
   - `launch.sh`
4. Take one mapkey reading as the baseline. Start both samplers under `setsid nohup`.
5. Launch the main backfill from the daemon container (or the webserver container if the daemon is above 250 MiB): `--from 2020-07-01 --to 2021-06-30`, tagged `dagster/priority` -1. Append `ATTEMPT3_BID`, `ATTEMPT3_LAUNCHED_UTC`, `ATTEMPT3_CHECK_BID=stmibsxt` and `ATTEMPT3_RELEASE` to `ids.env`. Verify there are 365 runs over 365 distinct partitions, all with priority -1.
6. Watch with `watch.sh` until 30 runs succeed. Then report:
   - the per-partition step table
   - the poll row and the projection
   - the max exposure step
   - bytes so far and the projection for 365
   - memory peaks so far
   - the July history-version check
   - the exact poll commands
7. Apply the stop rule. If nothing trips, return with the backfill running.

## Orchestrator, between batches (read only)

Poll every 15 to 30 minutes:

```
ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d dagster -At -F , -v bid=<ATTEMPT3_BID> < ~/projects/fire-exposure/load-checks/st-a4a6/attempt3/poll.sql'
ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At -F , < ~/projects/fire-exposure/load-checks/st-a4a6/exposure_age.sql'
```

The poll columns are active, success, failed, runs_total, elapsed_s, median_last10_s, latest_success_day and projected_total_s. The exposure_age columns are oldest_exposure_s and active_exposure_statements.

Launch batch 2 when any of these holds:
- active = 0
- failed > 0
- oldest_exposure_s > 1800
- projected_total_s > 86400 on two consecutive polls at least 10 minutes apart

Expected completion is 3.5 to 5 h after launch. While the backfill runs, the ship freeze holds: no `deploy/ship.sh`, no stack restart.

## Batch 2: finish, verify, document and commit (task a4a6-b2-finish)

1. Fast-forward to main if needed and load `ids.env`. Pick the path:
   - **A:** done and clean.
   - **B:** failures. Triage with kit:debugging and the redacted `failures.sql`, then retry transient ones once with a `--partitions` backfill. A deterministic defect goes to the stop procedure and NEEDS_HUMAN_INPUT.
   - **C:** stop rule. Run the stop procedure and report NEEDS_HUMAN_INPUT.
   - **D:** still running. Wait up to 4 h in `watch.sh` calls, then decide again, or report WAITING.
2. Final status:
   - Latest run per partition: 365 SUCCESS.
   - Backfill counts, wall duration and `steps.sql` output.
   - Per-month table and the 10 slowest dates.
   - 2021-02-02 across jfqimhwv, stmibsxt and attempt 3.
   - `meta.run` statuses and git_sha.
3. Coverage:
   - SP slices for SNPP, NOAA20 and MODIS: 365 each.
   - NOAA21: 0 slices and 0 hotspots.
   - 0 dates missing one of the three sensors.
   - `mart.exposure_computed` = 365.
   - History versions per date.
   - Already-loaded dates compared before and after with `comm`.
4. FIRMS cost: calls, bytes and transactions per source from `meta.fetch_log` joined to `meta.run`, and the availability GETs.
5. Wooroloo lookup. At radius 1000, at least one date from 2021-01-31 to 2021-02-06 must have `buildings_exposed` > 0.
6. Digests before the re-materialization: per date for the 3 seeded dates, a combined 365-date digest, history version counts and slice sha/`loaded_at`. Then re-materialize with `--partitions`, take the same digests after, and compare. All must be identical.
7. Run `fire-exposure check` for all 365 dates under `setsid nohup`. Every exit code must be 0 or 4. Tally the advisory checks.
8. Take the final mapkey reading and stop the samplers. Record:
   - mapkey peak for each attempt and overall
   - memory and CPU peaks against 80% of each limit (postgis 1638 of 2048, code 4915 of 6144, webserver 410 of 512, daemon 410 of 512 MiB)
   - OOMKilled and RestartCount
   - the daily tick and backup outcomes
   - disk, data directory and database sizes
9. Write the ops-log section, covering attempt 2, the 17:29Z release, the stmibsxt check, attempt 3 and an acceptance-criteria bullet. Write walkthrough 27.
10. Run the privacy scans, run the two gates, and commit the two docs files.

## Stop rule and stop procedure (both batches)

**Stop when either holds:**
- Any exposure step or statement runs longer than 1800 s. Under the st-38b3 form the expected maximum is about 60 s, so this signals a plan regression. Take a plan-only EXPLAIN of that date first.
- The realistic projected total exceeds 86400 s from launch with 10 or more runs succeeded (two polls at least 10 minutes apart).

**Procedure:**
1. Cancel this backfill's QUEUED runs with `terminate.py <BID> queued` (GraphQL SAFE_TERMINATE).
2. Let started runs finish (`drain.sh`, up to 60 min). Terminate them with `terminate.py <BID> started` only if their exposure statement passes 3600 s.
3. Cancel with `pg_cancel_backend` only orphaned transform backends, meaning those with no live run.
4. Leave `meta.run` rows, schedules, sensors and daily runs alone. Stop the samplers.
5. Report NEEDS_HUMAN_INPUT with:
   - the step table
   - the EXPLAIN of the slowest date
   - the projection

No SQL or code is changed in this story.

## What each check proves (acceptance criteria)

| Criterion | Proof |
| --- | --- |
| Every partition succeeded; status and duration in the ops-log | The backfill's runs are 365 SUCCESS and the latest run per partition in range is 365 SUCCESS. The ops-log has wall duration, a per-month table and the 10 slowest dates. |
| SP coverage and no NOAA-21 | The slice table shows 365 SP per sensor. The completeness query returns 0. The NOAA21 counts in `core.hotspot_slice` and `core.hotspot` are 0. The docs state the route()/unavailable mechanism. |
| Peak mapkey_status | The max `current_transactions` in the attempt-2 `mapkey.log` and in `attempt3/mapkey.log`, with UTC times, plus the before and after readings. |
| Wooroloo | The ST_Covers lookup gives 6558, and `mart.exposure_current` at radius 1000 has `buildings_exposed` > 0 on at least one date from 2021-01-31 to 2021-02-06. |
| Re-materialization | Identical per-date and combined digests, an unchanged history version count, and unchanged slice sha and `loaded_at` for 2020-10-30, 2021-03-16 and 2021-04-18. |
| Checks | `attempt3/checks/summary.txt` has 365 dates with exit codes only 0 or 4. |
| Walkthrough | `grep '^## ' docs/walkthroughs/27-backfill.md` prints What changed, Why, How to check and Likely questions, in order. |
| Privacy | `scripts/scan-identity` prints only the 5 baseline lines. The greps over the added lines find no IPv4, `/Users/`, `/home/`, `@`, em dash or whole-word 32-hex string. |

## Risks

- **Plan regression or slow dense dates.** Handled by the EXPLAIN in the preflight, per-step tracking, the robust projection and the stop rule.
- **Secrets.**
  - The MAP_KEY is read only inside the code container.
  - The sampler prints only `transaction*` fields.
  - Errors are pulled with the redacting `failures.sql`.
  - No env dumps, no `docker inspect` without `-f`, no `docker compose config`.
- **Shared host.** Only the 4 fire-exposure containers are touched. No restarts, prune, down, `--remove-orphans` or `ship.sh`. susanna is untouched.
- **Clock.** The host is on AEDT, so everything uses `date -u`.
- **Attempt-2 evidence.** Attempt 3 writes only to `attempt3/` and appends to `ids.env`.

## Implementation Notes

- 2026-11-22T12:02:31.816Z: 2026-11-22: waits on st-5424. In st-83f8 the exposure step for a freshly loaded date ran 40 to 44 min for about 2400 to 3600 passing hotspots, against about 2 min once core.hotspot was analyzed, because the transform is planned before autovacuum analyzes the new date. This backfill loads 365 new dates into a table that grows past the 10% autoanalyze threshold, so most dates would take the slow plan, and peak fire days would take hours each. Planner note for the next attempt: after st-5424 ships, time one dense partition (for example 2021-02-02) before launching all 365, because the indexed plan probes hotspot_geom_gist across every loaded date and its cost may grow as the season accumulates; ANALYZE does not fix that.
- 2026-11-22T15:18:54.409Z: Attempt 2 (2026-11-22) stopped by the plan's 24 h rule. Timing backfill jfqimhwv (2021-02-02, 13:43Z) succeeded: 3 SP slices, no NOAA-21 slice, 533 hotspots, exposure step 229 s, ANALYZE ran after the slice commit. Main backfill bxptqylm (2020-07-01 to 2021-06-30, 13:51Z, priority -1 on 365 runs) had 13 partitions succeeded and 0 failed when its 350 queued runs were cancelled at 15:15Z with SAFE_TERMINATE; the 2 started runs were left to finish. Exposure steps ran 516 to 963 s for 2020-07 dates at 2 concurrent runs (about 1 s per passing hotspot), so the realistic total was 35 to 90 h. The poll projection (about 11000 s) was wrong because a negative slope was clamped. The plan-only EXPLAIN shows an unindexed Nested Loop Semi Join over every building and radius even with fresh statistics; that is filed as st-38b3, and this story now depends on it. mapkey before reading: current_transactions=0, limit 5000 per 10 min. Memory peaks so far, all under 80 percent: postgis 455, code 943, webserver 130, daemon 225 MiB. Bytes: about 21 MB for 365 dates. Evidence stays in the st-a4a6 load-checks directory on luminosity (evidence.md, ids.env, steps-main-stopped.txt, explain-2021-02-02.txt, helper scripts). Next attempt: after st-38b3 ships, relaunch the full range; dates already loaded rerun idempotently, and an unchanged history version count also checks the rewrite. Restart both samplers, which stop after 48 h, and keep the mapkey peak across both attempts. Treat watch.sh exit 4 as advisory on dense dates.
- 2026-11-22T15:41:06.666Z: Drained 2026-11-22 15:40:51Z: backfill bxptqylm ended with 15 partitions succeeded (2020-07-01 to 2020-07-15), 350 cancelled and 0 active. Exposure steps ran 516 to 1514 s; 2020-07-15 was the slowest. Peak mapkey current_transactions was 18, at 13:51:26Z, against a limit of 5000 per 10 min. Samplers were stopped at 15:40Z. The full table is in steps-main-stopped.txt in the st-a4a6 load-checks directory on luminosity. The ship freeze is lifted.
- 2026-11-22T18:16:38.896Z: Heartbeat 18:16Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|334 STARTED|1 STARTING|1 SUCCESS|29 .
- 2026-11-22T18:56:39.268Z: Heartbeat 18:56Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|281 STARTED|2 SUCCESS|82 .
- 2026-11-22T19:36:39.701Z: Heartbeat 19:36Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|229 STARTED|2 SUCCESS|134 .
- 2026-11-22T20:16:40.079Z: Heartbeat 20:16Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|175 STARTED|2 SUCCESS|188 .
- 2026-11-22T20:56:40.497Z: Heartbeat 20:56Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|121 STARTED|1 STARTING|1 SUCCESS|242 .
- 2026-11-22T21:36:40.922Z: Heartbeat 21:36Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|68 STARTED|2 SUCCESS|295 .
- 2026-11-22T22:16:41.320Z: Heartbeat 22:16Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: QUEUED|18 STARTED|2 SUCCESS|345 .
- 2026-11-22T22:56:41.634Z: Heartbeat 22:56Z (lease refresh during attempt 3). Dagster runs created since 17:40Z by status: SUCCESS|368 .
- 2026-11-22T23:04:46.280Z: Attempt 3 complete. Backfill cxwrczyr 365 SUCCESS (16619 s); remat vyzsybdz digests unchanged; checks exit 4 on 365 dates, none blocking; Wooroloo POA 6558 19 buildings at 1 km on 2021-02-01. Docs reviewed (14 fixes) and committed as 261f9bc. Discovered work: st-3b92.

## Questions
