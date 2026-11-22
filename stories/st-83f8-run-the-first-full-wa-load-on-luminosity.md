---
id: st-83f8
title: Run the first full WA load on luminosity
type: chore
epic: st-06c6
priority: P1
depends_on: [st-66d1, st-d6af, st-f985, st-3931, st-8907]
touches: [data/SOURCES.md, docs/ops-log.md, docs/walkthroughs/25-first-load.md, tests/test_abs_fetch.py, tests/test_osm_fetch.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-22
---
## Description

Ends M2 and M4 with real data. On luminosity, through the deployed stack: `ref fetch-abs` and `ref load-abs`, then `ref fetch-osm` and `ref load-osm` (print the estimates first; the extract is about 1 GB, stored under `/mnt/data`), then turn on `daily_refresh` and materialize the 5 latest partitions. Record row counts, timings, disk use and peak `docker stats` memory per service in `docs/ops-log.md`; if a service peaked above 80% of its `mem_limit`, file a discovered-work story to raise it. Fill sha256 and retrieved dates in `data/SOURCES.md`. Database access as in epic E4.

## Acceptance Criteria

- [ ] `ref.mesh_block` holds as many rows as the WA mesh blocks in the ABS file; both numbers are in the ops-log entry.
- [ ] `ref.postal_area` and `ref.building_current` row counts are recorded, plus the share of buildings with NULL `mb_code_2021`; if that share is above 1%, a discovered-work story is filed.
- [ ] `mart.exposure_daily` has rows for each of the 5 latest dates, and `fire-exposure check` exits 0 or 4 for each.
- [ ] `daily_refresh` is running in Dagster and its next tick time is recorded.
- [ ] The ABS and OSM rows in `data/SOURCES.md` have sha256 and retrieved dates.
- [ ] `docs/walkthroughs/25-first-load.md` exists with the four walkthrough headings.

## Implementation Plan

# Plan for st-83f8 (attempt 3): finish the first full WA load on luminosity

Verified in the story worktree on 2026-11-22: the story branch is at dce5207 (main merged in) and main is at fccb6ecaf27ee89689ba4cf57bd972d8d57a77c6, which includes st-8907 and st-8518 and is not yet shipped. `deploy/ship.sh` takes a 40-character sha on main. `docs/ops-log.md` holds the section '2026-11-22 First full WA load on luminosity' (attempt-2 partial result, criteria 3 and 4 stated as not met) followed by the st-8518 section '2026-11-22 Code container memory measurement', which stays unchanged. `docs/walkthroughs/25-first-load.md` has the four headings and currently says the backfill failed. `data/SOURCES.md`, `tests/test_abs_fetch.py` and `tests/test_osm_fetch.py` are already done and are not touched again.

The ABS and OSM loads are done and must not be repeated (ref.mesh_block 43322, ref.postal_area 385, ref.building_current 388631, NULL mb_code_2021 387, ref.building_version 1 row). The raw tree under the data root is irreplaceable and is never written. The only remaining operational work is: ship the current main, restart the sampler, rerun the five-date backfill, run the checks, start the schedule and failure sensor if healthy, record peaks and sizes, and bring the ops-log entry and walkthrough 25 to the final result.

Hand-off file between tasks: the evidence file `st-83f8-evidence3.md` in the job tmp directory (outside the repo, untracked, no secrets, never copied into tracked files by path). Raw logs stay on luminosity under the load-checks directory in the project directory.

Rules for every task: no commits, no edits under `stories/**` or `scripts/scan-identity`, no full test suite, no story filing (report figures and errors; the orchestrator files stories), no secrets in any output, flat prose with no em dashes, and tracked text never holds an absolute home path, IPv4 address, email or ssh username. If a live step fails (a run fails, a check exits 3 or 1, a loader error), do not fix code, do not start the schedule; capture the scrubbed error and the state in the evidence file and report it.

## Steps (one batch per task, strictly sequential)

1. **T1 preflight, ship, sampler.** Read-only re-check of the loaded counts (stop if any differs). Record the stack state. `deploy/ship.sh --dry-run` then `deploy/ship.sh fccb6ecaf27ee89689ba4cf57bd972d8d57a77c6`. Verify four healthy containers, `current` symlink, `FIRE_EXPOSURE_GIT_SHA`, code container memory limit 6442450944, other-stack container count unchanged. Rename the old `stats.log` to `stats-attempt2-osm.log`, launch the sampler with `setsid nohup` so `stats.pid` holds the sampler's own pid, verify its command is `sh sampler.sh`.
2. **T2 backfill and checks.** Compute the five latest complete UTC dates on luminosity. Launch the `daily_assets` backfill with the schedule still off. Poll the dagster database until all runs end. Per date record `mart.exposure_daily` rows, exposed building totals, `core.hotspot` rows, `meta.run` rows, and the `fire-exposure check --date` exit code. Decide healthy or not.
3. **T3 schedule, sampler stop, measurements.** Only if every run succeeded and every check exited 0 or 4: start `daily_refresh` and `run_failure_alert`, confirm RUNNING, and record the next tick. Stop the sampler by its own pid file, compute per-service peaks against mem_limit, record disk and database sizes.
4. **T4 repo docs.** Update the ops-log section and walkthrough 25 to the final result using the evidence file, keeping earlier figures as history. Run `scripts/scan-identity`, a privacy grep on the changed files, and the two targeted source tests.

## What the tests prove

- `tests/test_abs_fetch.py::test_sources_register_rows` proves each of the four ABS register rows has a YYYY-MM-DD retrieved date and a 64-hex sha256. `tests/test_osm_fetch.py::test_sources_row` proves the same for `osm_buildings` in the form `<source sha> (filtered <filtered sha>)`. Both already pass and are rerun in T4 to prove the docs edit did not disturb the register.
- `scripts/scan-identity` proves the edited tracked text leaks no identity (only the known baseline lines under `stories/st-445e` and `stories/st-6527` may print).
- The operational acceptance criteria are proved by the recorded SQL results, `check` exit codes and Dagster state quoted in the ops-log entry, not by pytest.

## Unmet-AC rule

If a criterion cannot be met honestly (a date with zero exposed WA buildings gives zero `mart.exposure_daily` rows, a check exits 3, counts differ), record the fact in the ops-log and report it. Do not fabricate rows, substitute dates or edit data to force a match. Write the escalation paragraph to `<git-dir>/claude-escalation.md` only if blocked.

## Implementation Notes

- 2026-11-22T04:31:42.036Z: Attempt 1 (2026-11-22, build-flow): main 192a3e0 shipped to luminosity at 04:25Z (exit 0, no migrations pending, 4 containers healthy, other stacks untouched). ref fetch-abs landed the four ABS files (304M in the raw tree, 4 meta.fetch_log rows). ref load-abs then exited 1: the mesh block .prj has an unquoted EPSG code that the loader's root-authority regex rejects. Filed st-f985 for the fix and added it to depends_on. Nothing was loaded into ref. The docker stats sampler was stopped; its partial log is kept on luminosity as load-checks/stats-attempt1.log. Next attempt: ship current main (with st-f985), start a fresh sampler, run ref load-abs without re-fetching, then the OSM, Dagster and docs steps of the recorded plan.
- 2026-11-22T06:38:36.632Z: Attempt 2 (2026-11-22): shipped d7b4a43 (exit 0, no migrations pending, 4 containers healthy, 29 host containers before and after). ref load-abs rc 0 in 101 s: ref.mesh_block 43322 (5 without geometry), equal to the independent ogrinfo WA count 43322; ref.postal_area 385 (9494 and 9797 skipped); 0 geometry repairs. ref fetch-osm stopped at the estimate: Geofabrik australia-latest redirects to australia-261121.osm.pbf, which returns HTTP 404 (the directory page lists it; 261120 returns 200). No OSM data, Dagster backfill or schedule change yet. Sampler stopped at 06:38Z; peaks postgis 369.8 MiB, code 656.8, webserver 128.1, daemon 114.8 (all under 80%). Polling Geofabrik for up to 90 minutes before retrying the OSM, Dagster and docs steps.
- 2026-11-22T07:49:49.321Z: Attempt 2 segment 2 (2026-11-22). OSM loaded on luminosity: ref fetch-osm rc 0 in 291 s (australia-261121.osm.pbf, 977.0 MB; the dated file had returned HTTP 404 from about 06:24Z until 07:08Z), ref load-osm rc 0 in 45 s; ref.building_version 1 row (extract_date 2026-11-21, row_count 388631); ref.building_current 388631, NULL mb_code_2021 387 (0.100%, under 1%). Dagster backfill vxlphykv of daily_assets for 2026-11-17 to 2026-11-21 failed all 5 runs at firms_raw with FirmsTruncatedError: the live FIRMS area CSV has no trailing newline (filed st-8907, now a dependency). mart.exposure_daily 0 rows, core.hotspot 0, no checks run, daily_refresh and run_failure_alert still STOPPED. Code container peaked 3980.3 MiB of 4 GiB (97.2%) during the osmium clip, no OOM kill (filed st-8518). Geofabrik unserved-latest gap filed as st-deb5. Branch story/st-83f8 carries one commit with SOURCES.md (ABS and OSM rows), two tightened tests, the ops-log entry and walkthrough 25, written for this partial result. Next attempt, after st-8907 merges: ship current main with deploy/ship.sh; do NOT re-fetch or reload ABS or OSM (already loaded; the raw tree is irreplaceable); restart the memory sampler; backfill the 5 latest complete UTC dates; run fire-exposure check per date; start daily_refresh and run_failure_alert only if healthy and record the next tick; then update the ops-log entry and walkthrough 25, which now state criteria 3 and 4 as not met.
- 2026-11-22T11:12:05.453Z: Attempt 3, 2026-11-22: backfill incyuanw finished with 2026-11-17, 18, 19 and 21 SUCCESS. The 2026-11-20 exposure query was cancelled by the orchestrator at 11:03:47Z after 44 min (run 2753ab8a FAILURE) and rerun as backfill pmmeunwq (run e7fcb071 SUCCESS at 11:11:10Z; exposure step 120 s). Root cause: the exposure transform is planned before autovacuum analyzes core.hotspot for a newly loaded date, so the planner picks an unindexed nested loop. Filed as st-5424; not a blocker for st-83f8, whose ACs do not need it.

## Questions
