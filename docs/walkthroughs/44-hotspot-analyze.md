# 44 ANALYZE core.hotspot after each hotspot load

## What changed

- `src/fire_exposure/load/hotspots.py`: new `analyze_hotspots(conn)`, which runs `ANALYZE core.hotspot`. `replace_slice` is restructured so the slice transaction commits first, then `ANALYZE core.hotspot` runs as its own autocommit statement. It also runs for unchanged slices and empty slices. A failed `ANALYZE` is logged as a warning and not raised, so the committed load stands.
- `tests/test_hotspot_analyze.py`: five db-marked tests.
  - `test_exposure_plan_for_new_date_uses_hotspot_geom_gist`: loads a new date through `replace_slice` and checks with `EXPLAIN (FORMAT JSON)` that the exposed CTE of the exposure query scans `core.hotspot` through `hotspot_geom_gist`.
  - A control test: with `analyze_hotspots` disabled, the same load gives the slow plan, so the main test fails for the right reason.
  - A test that `ANALYZE` runs outside a transaction.
  - A test that unchanged and empty slices also run `ANALYZE`.
  - A test that a failed `ANALYZE` is not raised.
- `docs/ops-log.md`: a new entry, "Exposure plan for a newly loaded date", with the symptom, cause, evidence, fix and test.
- `docs/plans/2026-11-20-bushfire-exposure-design.md`: the `core.hotspot` row of the tables list now says the slice replacement is followed by `ANALYZE core.hotspot` in its own statement.

## Why

- st-83f8 saw the exposure step for 2026-11-20 run 44 min before it was cancelled, and the one for 2026-11-21 took 41 min. 2026-11-17 to 19 took 52 to 61 s, and a rerun of 2026-11-20 with current statistics took 120 s.
- The daily asset loads a date's hotspots and `compute_exposure` plans the exposure query seconds later, before autovacuum has analyzed `core.hotspot`. The new `utc_date` has no `pg_stats` entry.
- With no statistics the planner estimates 1 hotspot row. It picks a Nested Loop Semi Join over every building and radius (388631 x 3 rows) against a Materialize of the date's hotspots, with `st_dwithin` as an unindexed join filter. That is about 4 billion distance calls for 3589 passing hotspots on the 1 CPU postgis container.
- With statistics it uses an index scan on `hotspot_geom_gist`. Every daily run took the slow path, and peak-season hotspot counts would push it to hours.

## How to check

- `uv run pytest -q tests/test_hotspot_analyze.py` (needs Colima running and `scripts/db-up`)
- `uv run pytest -q`
- `uv run ruff check && uv run ruff format --check && uv run mypy`
- Nothing is shipped yet. Once main is shipped with `deploy/ship.sh` and the first daily run after the ship has finished, `last_analyze` should be within seconds of the newest hotspots load:

```sh
echo "SELECT relname, last_analyze, last_autoanalyze FROM pg_stat_user_tables WHERE schemaname = 'core' AND relname = 'hotspot'" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

## Likely questions

- Why not run `ANALYZE` inside `compute_exposure`? `ANALYZE` holds `ShareUpdateExclusiveLock` until commit and that lock conflicts with itself, so inside the exposure transaction it would serialize two concurrent runs.
- Why in `replace_slice` and not only in the Dagster asset? The CLI and the asset share `replace_slice`, so one place covers every writer.
- Why also after unchanged or empty slices? A crash between the commit and the `ANALYZE` leaves a loaded slice with no statistics, and a rerun finds the slice unchanged. An empty slice deletes rows, which also changes the statistics.
- Is the cost a concern? No. `ANALYZE` samples a fixed number of rows, so the cost does not grow with the table. At the season backfill the table holds about a million rows.
- What if `ANALYZE` fails? The failure is logged as a warning and the load stays committed.
- Why does the test load 10000 hotspots? With smaller counts the planner's estimate stayed low enough that it kept the Materialize shape even after `ANALYZE`, because the expression filters on instrument and confidence use default selectivity.
- When does it take effect? At the next `deploy/ship.sh` of main.
