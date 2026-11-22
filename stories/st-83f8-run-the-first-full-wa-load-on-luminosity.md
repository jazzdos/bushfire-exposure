---
id: st-83f8
title: Run the first full WA load on luminosity
type: chore
epic: st-06c6
priority: P1
depends_on: [st-66d1, st-d6af, st-f985, st-3931, st-8907]
touches: [docs/ops-log.md, data/SOURCES.md, docs/walkthroughs/25-first-load.md]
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

# Plan for st-83f8 (attempt 2): first full WA load on luminosity

Verified in the worktree and read-only on luminosity on 2026-11-22:

- The worktree HEAD, local `main` and the branch all sit at `d7b4a430016aa2f98cf7b1dda9b56d1f1ed4b050` (includes st-f985 and st-3931). `deploy/ship.sh` requires the sha to be an ancestor of local `main`; it is.
- luminosity runs release `192a3e0` and must be re-shipped at `d7b4a43`. Four fire-exposure containers are up. The old sampler is stopped (`stats.pid` is stale, `stats-attempt1.log` is kept). The raw tree holds the four ABS files from the attempt-1 fetch (as_of `20261122T042845Z`). Never fetch ABS again and never touch the raw tree.
- The `code` container holds the DSN, data root, `osmium` and `gdal-bin`, so `docker exec fire-exposure-code-1 fire-exposure ...` needs no secrets. Dagster CLI works in the daemon container with `-w /opt/dagster/workspace.yaml` (code location `fire_exposure`, grpc server `code:4000`).
- `daily_assets` (firms_raw, hotspots, exposure_daily) is partitioned by `DailyPartitionsDefinition(start 2020-07-01, UTC)`. Schedule `daily_refresh` (cron 17 2 * * * UTC) requests the five previous UTC dates. Sensor `run_failure_alert` is in `definitions.py`. Runs launch in the code container (DefaultRunLauncher), at most 2 at once.
- `mem_limit`: postgis 2g (80% = 1638.4 MiB), code 4g (3276.8 MiB), webserver and daemon 512m (409.6 MiB).
- `data/SOURCES.md` has empty retrieved and sha256 cells for the four ABS rows and `osm_buildings`. Nothing in `src/` upserts the register, so it is filled by hand through `fire_exposure.source_register.upsert`.
- `tests/test_abs_fetch.py::test_sources_register_rows` asserts empty retrieved and sha256 cells and must change. `tests/test_osm_fetch.py::test_sources_row` gets matching assertions.

Hand-off file between tasks: `~/.claude/jobs/baa0d544/tmp/st-83f8-evidence2.md` (untracked, outside the repo, no secrets). Attempt-1 evidence is in `st-83f8-evidence.md` in the same directory. Raw logs stay on luminosity under `~/projects/fire-exposure/load-checks/`.

Rules for every task: no commits, no edits under `stories/**`, no full test suite, no story filing by task agents (they report figures; the orchestrator files stories), no secrets in any output, flat prose with no em dashes, and tracked text never holds an absolute home path, IPv4 address, email or ssh username. If a live step hits a loader defect, stop, capture the exact error and state, and report it in the final message without fixing.

## Steps (one batch per task, strictly sequential)

1. **T1 preflight, ship, sampler.** Record preflight state; `deploy/ship.sh --dry-run` then `deploy/ship.sh d7b4a430016aa2f98cf7b1dda9b56d1f1ed4b050`; verify four healthy containers, `current` symlink, `FIRE_EXPOSURE_GIT_SHA`, migrations complete; start a fresh detached `docker stats` sampler on the four fire-exposure containers only, with its pid file.
2. **T2 ABS load.** Run `ref load-abs` only (timed, logged). Independent WA mesh block count from the landed zip with `ogrinfo` against `ref.mesh_block` count; postal area count; abs_edition; geometry repairs.
3. **T3 OSM.** `ref fetch-osm` estimate, then `--yes --threshold-mb 1500` detached and polled; `ref load-osm` timed; `ref.building_version`, `ref.building_current` count, NULL `mb_code_2021` share, disk use.
4. **T4 Dagster.** Backfill `daily_assets` for the five latest complete UTC dates; verify `mart.exposure_daily` rows and `fire-exposure check` exit codes; only after that start `daily_refresh` and `run_failure_alert`; record the next tick; stop the sampler and compute peak memory per service against 80% of each `mem_limit`.
5. **T5 repo files.** Tighten the two source tests first (they fail), fill `data/SOURCES.md` via `upsert` (they pass), append the ops-log entry, write `docs/walkthroughs/25-first-load.md`, run only the two targeted tests, ruff, mypy and `scripts/scan-identity`.

## What the tests prove

- `test_sources_register_rows` proves each of the four ABS register rows has a YYYY-MM-DD retrieved date and a 64-hex sha256. `test_sources_row` proves the same for `osm_buildings`, with the cell in the form `<source sha> (filtered <filtered sha>)`.
- `scripts/scan-identity` proves the new tracked text leaks no identity (only the known baseline lines under `stories/st-445e` and `stories/st-6527` may print).
- The operational acceptance criteria are proved by the recorded SQL results, `check` exit codes and Dagster state quoted in the ops-log entry, not by pytest.

## Unmet-AC rule

If an acceptance criterion cannot be met honestly (a date with no exposed WA buildings gives zero `mart.exposure_daily` rows, `check` exits 3, counts differ), record the fact in the ops-log. Do not fabricate rows, substitute dates or edit data to force a match. Write the escalation paragraph to `<git-dir>/claude-escalation.md` only if blocked.

## Implementation Notes

- 2026-11-22T04:31:42.036Z: Attempt 1 (2026-11-22, build-flow): main 192a3e0 shipped to luminosity at 04:25Z (exit 0, no migrations pending, 4 containers healthy, other stacks untouched). ref fetch-abs landed the four ABS files (304M in the raw tree, 4 meta.fetch_log rows). ref load-abs then exited 1: the mesh block .prj has an unquoted EPSG code that the loader's root-authority regex rejects. Filed st-f985 for the fix and added it to depends_on. Nothing was loaded into ref. The docker stats sampler was stopped; its partial log is kept on luminosity as load-checks/stats-attempt1.log. Next attempt: ship current main (with st-f985), start a fresh sampler, run ref load-abs without re-fetching, then the OSM, Dagster and docs steps of the recorded plan.
- 2026-11-22T06:38:36.632Z: Attempt 2 (2026-11-22): shipped d7b4a43 (exit 0, no migrations pending, 4 containers healthy, 29 host containers before and after). ref load-abs rc 0 in 101 s: ref.mesh_block 43322 (5 without geometry), equal to the independent ogrinfo WA count 43322; ref.postal_area 385 (9494 and 9797 skipped); 0 geometry repairs. ref fetch-osm stopped at the estimate: Geofabrik australia-latest redirects to australia-261121.osm.pbf, which returns HTTP 404 (the directory page lists it; 261120 returns 200). No OSM data, Dagster backfill or schedule change yet. Sampler stopped at 06:38Z; peaks postgis 369.8 MiB, code 656.8, webserver 128.1, daemon 114.8 (all under 80%). Polling Geofabrik for up to 90 minutes before retrying the OSM, Dagster and docs steps.
- 2026-11-22T07:49:49.321Z: Attempt 2 segment 2 (2026-11-22). OSM loaded on luminosity: ref fetch-osm rc 0 in 291 s (australia-261121.osm.pbf, 977.0 MB; the dated file had returned HTTP 404 from about 06:24Z until 07:08Z), ref load-osm rc 0 in 45 s; ref.building_version 1 row (extract_date 2026-11-21, row_count 388631); ref.building_current 388631, NULL mb_code_2021 387 (0.100%, under 1%). Dagster backfill vxlphykv of daily_assets for 2026-11-17 to 2026-11-21 failed all 5 runs at firms_raw with FirmsTruncatedError: the live FIRMS area CSV has no trailing newline (filed st-8907, now a dependency). mart.exposure_daily 0 rows, core.hotspot 0, no checks run, daily_refresh and run_failure_alert still STOPPED. Code container peaked 3980.3 MiB of 4 GiB (97.2%) during the osmium clip, no OOM kill (filed st-8518). Geofabrik unserved-latest gap filed as st-deb5. Branch story/st-83f8 carries one commit with SOURCES.md (ABS and OSM rows), two tightened tests, the ops-log entry and walkthrough 25, written for this partial result. Next attempt, after st-8907 merges: ship current main with deploy/ship.sh; do NOT re-fetch or reload ABS or OSM (already loaded; the raw tree is irreplaceable); restart the memory sampler; backfill the 5 latest complete UTC dates; run fire-exposure check per date; start daily_refresh and run_failure_alert only if healthy and record the next tick; then update the ops-log entry and walkthrough 25, which now state criteria 3 and 4 as not met.

## Questions
