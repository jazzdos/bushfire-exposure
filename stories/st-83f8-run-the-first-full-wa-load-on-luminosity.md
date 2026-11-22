---
id: st-83f8
title: Run the first full WA load on luminosity
type: chore
epic: st-06c6
priority: P1
depends_on: [st-66d1, st-d6af, st-f985, st-3931]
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

# Plan for st-83f8: first full WA load on luminosity

This story is almost all live operations on luminosity, followed by three tracked-file edits. Findings from the worktree and a read-only look at luminosity:

- **Deployed release is stale.** `~/projects/fire-exposure/current` on luminosity points at `ecbd43d`. Main is `192a3e0`, which includes st-0be7 and st-d6af (Kuma removed, four `op://` refs). `deploy/ship.sh <40-char main sha>` must run first. It builds on luminosity, migrates, flips `current` and restarts `fire-exposure.service`. The restart takes about 6 s and touches nothing else.
- **Stack is up.** Four containers: `fire-exposure-{postgis,code,dagster-webserver,dagster-daemon}-1`. Dagster is 1.13.31. `/mnt/data` has 2.3T free.
- **How to run the CLI.** The `code` container already has `FIRE_EXPOSURE_DSN`, `FIRMS_MAP_KEY`, `FIRE_EXPOSURE_DATA_ROOT`, `osmium` and `gdal-bin`, so `docker exec fire-exposure-code-1 fire-exposure ...` needs no secrets and no `op run`. Because exec'd processes share the code container's cgroup, the docker stats memory figure covers them, which is what the 80% of `mem_limit` check needs. Plain `docker exec` has no `-T`; leave off `-t` for a non-tty.
- **Database access.** `ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At' <<< "SQL"`. The `dagster` database is `-d dagster`.
- **mem_limits.** code 4g (80% is 3.2 GiB), postgis 2g (1.6 GiB), webserver and daemon 512m (409.6 MiB). The daemon and webserver may well exceed 80%.
- **Tests that must change.** `tests/test_abs_fetch.py::test_sources_register_rows` asserts `retrieved == ""` and `sha256 == ""` for the four ABS rows. Filling `data/SOURCES.md` breaks it, so it is rewritten to require an ISO date and a 64-hex sha. `tests/test_osm_fetch.py::test_sources_row` gets the same extra assertions for `osm_buildings`.
- **Rules that shape the plan.**
  - Do not commit. Do not edit `stories/**` by hand; file discovered-work stories with the `story create` CLI only.
  - Do not run the full suite.
  - `docs/ops-log.md` becomes public. It gets counts and results only: no other stacks' container names, addresses or paths, no IPv4 addresses, no absolute home-directory paths, no emails, no MAP_KEY, no webhook.
  - Chat and docs prose is flat and factual, with no em dashes.
- **Evidence file.** The tasks run in order and hand figures to each other through `/tmp/st-83f8-evidence.md`. It is untracked and holds no secrets. Raw logs stay on luminosity under `~/projects/fire-exposure/load-checks/`.
- **Ordering.** The load order is: ship, ABS fetch and load, OSM fetch and load, Dagster backfill of the 5 latest dates, checks, then turn on the schedule and the failure sensor. The schedule goes on after the backfill is verified so a broken first run cannot raise scheduled alerts. `ref.building` needs `ref.mesh_block` loaded first, which is why ABS comes before OSM.
- **Unmet-AC rule.** If an acceptance criterion cannot be met honestly, record the fact in the ops-log. Examples: a date with no exposed WA buildings gives zero `mart.exposure_daily` rows, or `check` exits 3. Do not fabricate rows, do not substitute other dates, and write the escalation paragraph if blocked.

## Steps

1. **Preflight, ship and sampler** (task T1).
   - Record luminosity's current sha, the main sha, `df` and `du` for the data root's `raw`, `interim`, `pg` and `dagster` trees, and the count of running containers.
   - Run `deploy/ship.sh --dry-run`, then `deploy/ship.sh <main sha>`.
   - Verify the four containers are healthy, `current` points at the new sha, `FIRE_EXPOSURE_GIT_SHA` in the code container equals it, and `meta.schema_migrations` is complete.
   - Start the background `docker stats` sampler on luminosity, writing to `~/projects/fire-exposure/load-checks/stats.log` and logging its PID.
2. **ABS** (task T2).
   - Run `ref fetch-abs` without `--yes` to print the byte estimate, then with `--yes` if it refuses over the 200 MB threshold.
   - Run `ref load-abs`, timing each command.
   - Count WA mesh blocks in the landed ABS zip with `ogrinfo`, filtering `STE_CODE21` to the state code that `load-abs` prints.
   - Query `ref.mesh_block` (total and geom NULL), `ref.postal_area` and `meta.fetch_log` (sha256 and as_of per ABS dataset).
   - The AC requires the two mesh block numbers to be equal.
3. **OSM** (task T3).
   - Run `ref fetch-osm` without `--yes` to print the extract name and byte estimate, then with `--yes` and `--threshold-mb 1500`, detached with nohup and polled.
   - Run `ref load-osm`, also timed.
   - Record the `ref.building_version` row (extract_date, source_sha256, filtered_sha256, row_count) and the `meta.fetch_log` row for the filtered PBF.
   - Record `ref.building_current` count and the NULL `mb_code_2021` share.
   - If that share is above 1%, file a discovered-work story with the story CLI.
4. **Dagster** (task T4).
   - Backfill the `daily_assets` job for the 5 latest complete UTC dates (yesterday back to five days ago) with `dagster job backfill` inside the daemon container.
   - Monitor through the `dagster` database until all runs finish.
   - Check `mart.exposure_daily` and `mart.exposure_computed` per date.
   - Run `fire-exposure check --date D` for each date and expect exit 0 or 4.
   - Start the `daily_refresh` schedule and the `run_failure_alert` sensor, confirm RUNNING, and record the next tick time via GraphQL.
   - Stop the sampler, compute peak memory per service and compare with 80% of each `mem_limit`.
   - If any service peaked above 80%, file a discovered-work story to raise its limit.
5. **Repo files** (task T5).
   - Update `data/SOURCES.md` using `fire_exposure.source_register.upsert` (retrieved is a date, sha256 comes from `meta.fetch_log` and `ref.building_version`).
   - Update the two source tests.
   - Add the ops-log entry to `docs/ops-log.md`.
   - Write `docs/walkthroughs/25-first-load.md` with the four H2 headings.
   - Run only the two targeted tests, ruff, mypy and `scripts/scan-identity`.

## What the tests prove

- The tightened `test_sources_register_rows` proves each ABS register row carries a retrieved date (YYYY-MM-DD) and a full sha256. `test_sources_row` proves the same for `osm_buildings` and that the cell starts with the 64-hex source sha.
- `scripts/scan-identity` proves the new tracked text has no identity leaks. Its only output should be the known `stories/st-445e` and `stories/st-6527` baseline lines.
- The operational acceptance criteria are proved by the recorded queries, which are quoted in the ops-log entry, not by pytest.

## Implementation Notes

- 2026-11-22T04:31:42.036Z: Attempt 1 (2026-11-22, build-flow): main 192a3e0 shipped to luminosity at 04:25Z (exit 0, no migrations pending, 4 containers healthy, other stacks untouched). ref fetch-abs landed the four ABS files (304M in the raw tree, 4 meta.fetch_log rows). ref load-abs then exited 1: the mesh block .prj has an unquoted EPSG code that the loader's root-authority regex rejects. Filed st-f985 for the fix and added it to depends_on. Nothing was loaded into ref. The docker stats sampler was stopped; its partial log is kept on luminosity as load-checks/stats-attempt1.log. Next attempt: ship current main (with st-f985), start a fresh sampler, run ref load-abs without re-fetching, then the OSM, Dagster and docs steps of the recorded plan.

## Questions
