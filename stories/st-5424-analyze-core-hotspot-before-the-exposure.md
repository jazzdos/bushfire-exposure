---
id: st-5424
title: Analyze core.hotspot before the exposure transform is planned
type: bug
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [docs/ops-log.md, docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/44-hotspot-analyze.md, src/fire_exposure/load/hotspots.py, tests/test_hotspot_analyze.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---

## Description

Found in st-83f8 (2026-11-22, backfill on luminosity). The exposure step for 2026-11-20 ran 44 min before it was cancelled and the one for 2026-11-21 took 41 min, while 2026-11-17 to 19 took 52 to 61 s. Rerun at 11:08Z with current statistics, the 2026-11-20 exposure step took 120 s. Cause: daily_assets fetches and loads a date's hotspots, then compute_exposure in src/fire_exposure/exposure.py plans src/fire_exposure/sql/transforms/exposure_daily.sql seconds later, before autovacuum has analyzed core.hotspot. With no pg_stats entry for the new utc_date the planner estimates 1 hotspot row. In the exposed CTE it then picks a Nested Loop Semi Join over every building and radius (388631 x 3 rows) against a Materialize of the date's hotspots with st_dwithin as an unindexed join filter, about 4 billion distance calls for 3589 passing hotspots on the 1 CPU postgis container. With statistics it uses an index scan on hotspot_geom_gist instead. Timing evidence: autoanalyze of core.hotspot ran at about :06 past each minute (3 autoanalyzes in the run); the 2026-11-20 exposure step started 10:19:02Z, 4 s before the analyze that first included that date; 2026-11-19 started 10:19:07Z and took 61 s; 2026-11-21 started 10:21:28Z, before the 10:22:06Z analyze. EXPLAIN for a date not yet in pg_stats (2026-11-22) shows the slow plan. Every daily_refresh tick computes exposure for a date loaded seconds earlier, so every daily run takes this path, and peak-season hotspot counts would push it to hours. Suggested fix: ANALYZE core.hotspot in its own statement after the hotspot load commits (src/fire_exposure/load/hotspots.py), not inside the compute_exposure transaction, because ANALYZE takes a ShareUpdateExclusiveLock that would serialize two concurrent exposure runs until commit. Out of scope for st-83f8, a live-load story that changes no code.

## Acceptance Criteria

- [ ] A db-marked test loads hotspots for a utc_date that has no pg_stats entry through the same load path daily_assets uses and then asserts that EXPLAIN of the exposure transform for that date scans core.hotspot through hotspot_geom_gist in the exposed CTE
- [ ] The test fails on the code before the fix and passes after it
- [ ] ANALYZE of core.hotspot runs outside the compute_exposure transaction
- [ ] docs/ops-log.md records the cause with the st-83f8 timings and states that the fix takes effect when main is next shipped with deploy/ship.sh
- [ ] docs/walkthroughs/44-hotspot-analyze.md (or the next free number) exists with the H2 sections What changed and Why and How to check and Likely questions

## Implementation Plan

## Findings from exploring the worktree (verified against reality)

- `replace_slice` in `src/fire_exposure/load/hotspots.py` is the only function that writes `core.hotspot`. Its only caller is `_load` in `src/fire_exposure/cli/hotspots.py` (line ~261), which is reached by the CLI `hotspots load`/fetch commands and by the dagster asset `hotspots` through `steps.load_hotspots` (`src/fire_exposure/orchestration/steps.py`). `src/fire_exposure/catchup.py` only reads `core.hotspot_slice`. So putting the ANALYZE at the end of `replace_slice`, after its `with conn.transaction():` block, covers every write path.
- `compute_exposure` (`src/fire_exposure/exposure.py`) runs the transform inside `conn.transaction()`. It needs no change: the ANALYZE happens earlier, in the load, as its own autocommit statement.
- Prototype (scratch DB on the local test PostGIS, 127.0.0.1:55432) reproduced the plan flip with this fixture: 20000 point buildings in one building version (grid, 100 m spacing), 3 days x 1000 hotspots loaded and then `ANALYZE core.hotspot`, `ANALYZE ref.building`, `ANALYZE ref.mesh_block`, `ANALYZE ref.static_heat_source`, and a new date with 10000 hotspots loaded through `replace_slice` without an ANALYZE. `EXPLAIN (FORMAT JSON)` of `TRANSFORM_PATH` text then shows a `Nested Loop Semi Join` whose inner side is `Materialize` over `Index Scan using hotspot_sensor_utc_date_idx` with `st_dwithin` as join filter (estimated rows 5 to 9). After `ANALYZE core.hotspot` the Semi join's inner side is `Index Scan using hotspot_geom_gist`. Smaller new-date counts (2000 to 3500) are NOT robust: the planner kept the Materialize shape after ANALYZE for some building counts because expression filters (`upper(instrument)`, `lower(btrim(confidence))`) keep the row estimate low. 10000 new-date hotspots with 20000 buildings flipped reliably in every size tried (5000 to 40000 buildings, 10000 to 20000 hotspots), so use 10000 and 20000.
- The shape of the plan tree varies (the Semi join can sit under different parents), so the test finds the exposed CTE by structure: an `Index Scan` node with `Index Name` `hotspot_geom_gist` that has an ancestor with `Join Type` `Semi`. In the hit and buffer_union CTEs `core.hotspot` is scanned by `hotspot_sensor_utc_date_idx`, never the gist, so a gist scan under a Semi join can only be the exposed CTE.
- Design doc `docs/plans/2026-11-20-bushfire-exposure-design.md` line 85 (the `core.hotspot` table row, "Whole (sensor, date) slice replaced in one transaction") is the one sentence worth extending. Walkthrough 44 is free (43 is the last).

## Design

1. New public function `analyze_hotspots(conn)` in `src/fire_exposure/load/hotspots.py`: executes `ANALYZE core.hotspot` as its own autocommit statement. A `psycopg.Error` is caught and logged as a warning (the load has already committed; failing the run would only force a retry that reports "unchanged"). `replace_slice` keeps its precondition checks and `validate_slice`, moves the existing transaction block into a private `_replace_in_transaction(...)` that returns the `SliceLoadResult`, then calls `analyze_hotspots(conn)` and returns the result. ANALYZE therefore runs after the slice transaction has committed, on every non-raising outcome: created, replaced, unchanged (covers a crash between commit and ANALYZE on an earlier run) and empty slice (the DELETE changed the table). A raise (downgrade, empty refusal, date error) skips it because nothing changed. ANALYZE samples a fixed number of rows, so the cost stays small up to the roughly one million row season backfill; it takes ShareUpdateExclusiveLock only for its own short statement, never inside `compute_exposure`'s transaction.
2. Module docstring of `load/hotspots.py` gets rule 7 for this. No change to `exposure.py` logic.

## Steps (TDD)

1. Write `tests/test_hotspot_analyze.py` (db-marked) with the fixture above and run the AC test against UNFIXED code. It must fail on the plan assertion (no `hotspot_geom_gist` under a Semi join), not on an import or setup error. Record the failure output.
2. Implement `analyze_hotspots` and the `replace_slice` restructure. Re-run: the tests pass.
3. Docs: ops-log entry, walkthrough `docs/walkthroughs/44-hotspot-analyze.md`, design doc sentence. Run `scripts/scan-identity` (must print only the known baseline lines in stories/st-445e and stories/st-6527 files).
4. Do not run `deploy/ship.sh`, touch luminosity state, or commit. The orchestrator ships main after the story merges.

## What each test proves (`tests/test_hotspot_analyze.py`)

- `test_exposure_plan_for_new_date_uses_hotspot_geom_gist`: after loading a new date through `replace_slice` with no other ANALYZE, EXPLAIN of the exposure transform scans `core.hotspot` through `hotspot_geom_gist` under a Semi join. Fails before the fix (Materialize plan), passes after (acceptance criteria 1 and 2).
- `test_fixture_without_analyze_shows_the_slow_plan`: control. With `hotspots.analyze_hotspots` monkeypatched to a no-op the same fixture shows no gist scan under a Semi join, proving the fixture is sensitive to the missing statistics and the main test is not vacuous.
- `test_analyze_runs_after_the_slice_commits`: a wrapper around `conn.execute` records `conn.info.transaction_status` when the statement text is `ANALYZE core.hotspot`; it is `IDLE` (outside any transaction) and `pg_stats` has rows for `core.hotspot` (acceptance criterion 3).
- `test_analyze_runs_for_unchanged_and_empty_slices`: a second identical load (unchanged) and an empty-body load with `allow_empty=True` each issue one ANALYZE.
- `test_analyze_failure_is_logged_not_raised`: a failing ANALYZE does not fail the load, the slice is committed, and a warning is logged.
- Existing tests in `tests/test_load_hotspots.py`, `tests/test_cli_hotspots.py`, `tests/test_orchestration.py` must still pass (run them targeted; the final verification stage runs the full suite).

## Implementation Notes

- 2026-11-22T13:07:50.304Z: Shipped 2026-11-22: deploy/ship.sh --dry-run then deploy/ship.sh b9c5c244c065314bdd42fb93c29a5648431d917d ran 13:06:15Z to 13:06:39Z and exited 0 (no migrations to apply). Afterwards the current release and FIRE_EXPOSURE_GIT_SHA in the code container matched b9c5c24, fire-exposure.service was active, the 4 fire-exposure containers were up with postgis and code healthy, the host ran 29 containers as before, meta.schema_migrations held 12 rows, ref.building_current was 388631, mart.exposure_daily covered 5 dates, the code container kept HostConfig.Memory 6442450944 with OOMKilled false, and fire_exposure.load.hotspots in the container has analyze_hotspots. daily_refresh and run_failure_alert are still RUNNING; the other 3 schedules are STOPPED as before. No run was in flight at ship time. The ops-log line saying the fix is not yet shipped predates this ship.

## Questions
