# 45 Exposure transform probes the building index

## What changed

- `src/fire_exposure/sql/transforms/exposure_daily.sql`:
  - New `passing_set AS MATERIALIZED` CTE, a copy of the date's passing hotspots (id and geometry).
  - New `nearby AS MATERIALIZED` CTE: `passing_set` cross joined with `radius`, joined to `version_building` on `ST_DWithin`. It holds one row per (radius, building, hotspot) match.
  - `exposed` now counts `SELECT DISTINCT radius_m, osm_type, osm_id, poa_code_2021` over `nearby`, grouped by radius and Postal Area. It replaces the EXISTS semi-join.
  - `hit` now counts distinct hotspots per radius and Postal Area from `nearby`.
  - Unchanged: the `passing AS NOT MATERIALIZED` CTE (the publish SQL copies it and `tests/test_publish.py` extracts it by regex), `version_building`, `buffer_union`, `abs_exposed`, `counted` and the final SELECT. The header comments explain the new shape.
- `tests/exposure_plan_helpers.py` (new): the hotspot and building fixture and the plan checks. `meta`, `make_rows` and `load_day` moved here from `tests/test_hotspot_analyze.py`. It also holds `explain_exposure`, the row-estimate helpers and the plan-node checks.
- `tests/test_exposure_plan.py` (new): 4 db-marked cases.
  - `[3-old-dates]` and `[10-old-dates]`: a new date with fresh statistics and an underestimated passing filter. The test asserts the preconditions, then that the plan probes the building GiST index, has no Nested Loop with an `st_dwithin` Join Filter, and does not Seq Scan the building partition.
  - `[analyzed]` and `[not-analyzed]`: a dense new date loaded with and without `analyze_hotspots`, with the same plan checks.
- `tests/test_hotspot_analyze.py`: the two plan tests (`test_exposure_plan_for_new_date_uses_hotspot_geom_gist` and `test_fixture_without_analyze_shows_the_slow_plan`) and their local fixture code are removed. The three ANALYZE tests are unchanged.
- `docs/plans/2026-11-20-bushfire-exposure-design.md`: the "Counts are of distinct buildings" bullet under Exposure definition now describes DISTINCT over the index matches in place of the semi-join.
- `docs/ops-log.md`: new entry "2026-11-22 Exposure transform probes the building index" with the luminosity check, and a final "Correction (st-38b3)" bullet in the st-5424 entry that points to it. ANALYZE alone did not restore the indexed plan.

## Why

- Figures from luminosity:
  - 2021-02-02 alone took 229 s in the exposure step for 533 hotspots with fresh statistics (last_analyze 13:43:39Z, after the slice commit; the date's index scan estimated at 533 rows).
  - The first 2020-07 backfill dates took 516 to 963 s each at 2 concurrent runs.
  - NRT dates with 2000 to 4400 hotspots took 40 min or more.
  - The 365-date st-a4a6 backfill projected at 35 to 90 h, and its queued runs were cancelled after 13 dates.
- Cause: the passing filter uses `upper(h.instrument)` and `lower(btrim(h.confidence))`. These expressions have no statistics and get default selectivity, so the planner estimates about 1 row however fresh the statistics are. An EXISTS semi-join keeps the buildings on the outside and cannot be unique-ified on `ST_DWithin`, so the plan is a Nested Loop Semi Join over 388631 x 3 building and radius rows with an unindexed `st_dwithin` Join Filter.
- Rejected alternative 1, extended statistics on the filter expressions. They depend on statistics freshness. Even with accurate estimates, EXISTS probes `hotspot_geom_gist` once per building and radius, and that index spans every loaded date, so the cost grows with the dates loaded.
- Rejected alternative 2, an analyzed temp table. It needs DDL and an ANALYZE inside the compute transaction, and it still leaves the EXISTS shape.
- The new form drives the match from the date's passing hotspots in a MATERIALIZED CTE. That CTE has no index, so the only indexed path is a nested loop that probes the building partition GiST index once per passing hotspot and radius. The 1-row underestimate only makes the probe look cheaper. The old `hit` CTE already used this probe.
- The results are identical:
  - DISTINCT per (radius, building) is the same set as EXISTS per (building, radius).
  - `hit` counts the same matches, now read from `nearby`.
  - `buffer_union` keeps its own inlined scan of `passing`, so the ABS dwellings figures are computed exactly as before.

## How to check

- Red run, against the SQL before the change (`uv run pytest -q tests/test_exposure_plan.py`), 4 failed:

```
FAILED tests/test_exposure_plan.py::test_exposure_plan_with_underestimated_filter_probes_building_gist[3-old-dates]
FAILED tests/test_exposure_plan.py::test_exposure_plan_with_underestimated_filter_probes_building_gist[10-old-dates]
FAILED tests/test_exposure_plan.py::test_exposure_plan_for_new_date_probes_building_gist_with_or_without_analyze[analyzed]
FAILED tests/test_exposure_plan.py::test_exposure_plan_for_new_date_probes_building_gist_with_or_without_analyze[not-analyzed]
```

  The assertion lines were `assert ['st_dwithin(...e precision)'] == []` for the three cases with an unindexed join filter, and `assert 'building_v1' not in {'building_v1', 'hotspot', 'mesh_block', 'static_heat_source'}` for `[analyzed]`, whose plan probes `hotspot_geom_gist` but Seq Scans every building.
- Green run: `uv run pytest -q tests/test_exposure_plan.py` gives `4 passed`. Needs Colima running and `scripts/db-up`.
- Luminosity check, read-only. The script (kept in `load-checks/st-38b3/` on luminosity, not in this repo) runs the new SQL in the code container with the parameters `compute_exposure` passes, inside one transaction that is always rolled back. Before each timing run, check that no Dagster run is active, that no exposure statement is active, and that the time is outside 02:10Z to 04:00Z.

```
echo "SELECT status, count(*) FROM runs WHERE status IN ('STARTED','STARTING','QUEUED','CANCELING') GROUP BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d dagster -At'
echo "SELECT count(*) FROM pg_stat_activity WHERE datname = 'exposure' AND state = 'active' AND pid <> pg_backend_pid()" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
ssh luminosity 'mkdir -p ~/projects/fire-exposure/load-checks/st-38b3 && cp ~/projects/fire-exposure/load-checks/st-a4a6/explain.py ~/projects/fire-exposure/load-checks/st-38b3/explain.py'
scp check.py luminosity:projects/fire-exposure/load-checks/st-38b3/check.py
scp src/fire_exposure/sql/transforms/exposure_daily.sql luminosity:projects/fire-exposure/load-checks/st-38b3/exposure_daily.sql
echo "SELECT utc_date, sum(row_count) FROM core.hotspot_slice WHERE product = 'NRT' GROUP BY 1 ORDER BY 1" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
echo "SELECT max(loaded_at) FROM core.hotspot_slice WHERE utc_date = '2026-11-17'" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
echo "SELECT max(finished_at) FROM meta.run WHERE partition_date = '2026-11-17' AND status = 'succeeded'" | ssh luminosity 'docker exec -i fire-exposure-postgis-1 psql -U postgres -d exposure -At'
ssh luminosity 'cd ~/projects/fire-exposure/load-checks/st-38b3 && docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat check.py)" passing 2026-11-17 < exposure_daily.sql > passing-2026-11-17.txt 2>&1; cat passing-2026-11-17.txt'
ssh luminosity 'cd ~/projects/fire-exposure/load-checks/st-38b3 && docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat check.py)" compare 2021-02-02 < exposure_daily.sql > compare-2021-02-02.txt 2>&1; cat compare-2021-02-02.txt'
ssh luminosity 'cd ~/projects/fire-exposure/load-checks/st-38b3 && docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat check.py)" compare 2026-11-17 < exposure_daily.sql > compare-2026-11-17.txt 2>&1; cat compare-2026-11-17.txt'
ssh luminosity 'cd ~/projects/fire-exposure/load-checks/st-38b3 && docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat check.py)" analyze 2021-02-02 < exposure_daily.sql > analyze-2021-02-02-1.txt 2>&1; cat analyze-2021-02-02-1.txt'
ssh luminosity 'cd ~/projects/fire-exposure/load-checks/st-38b3 && docker exec -i fire-exposure-code-1 /app/.venv/bin/python -I -c "$(cat check.py)" analyze 2026-11-17 < exposure_daily.sql > analyze-2026-11-17.txt 2>&1; cat analyze-2026-11-17.txt'
```

  Repeat the `analyze 2021-02-02` command twice more with output files `-2` and `-3`. The `passing` mode was also run for 2021-02-02 and the other four NRT dates, and 2026-11-17 was the densest.
- Observed on luminosity at 16:36Z to 16:38Z on 2026-11-22:
  - Passing hotspots: 2021-02-02 518, 2026-11-17 4357 (the densest NRT date), 2026-11-18 3648, 2026-11-19 3515, 2026-11-20 3589, 2026-11-21 2386.
  - Both dates' mart runs finished after the latest slice load.
  - Compare, 2021-02-02: 33 new rows, 33 mart rows, only in new 0, only in mart 0, checksum equal.
  - Compare, 2026-11-17: 114 new rows, 114 mart rows, only in new 0, only in mart 0, checksum equal.
  - Execution Time for 2021-02-02: 10.94 s, 10.55 s and 11.27 s, median 10.94 s, against 229 s for the previous form (21 times faster).
  - Execution Time for 2026-11-17: 5.44 s.
  - The `CTE nearby` subtree in both plans is a Nested Loop over `CTE Scan on passing_set` with a Bitmap Index Scan on `building_v1_geom_idx`. Neither plan has a Seq Scan on `building_v1` or an `st_dwithin` Join Filter.
- `uv run pytest -q`
- `uv run ruff check && uv run ruff format --check && uv run mypy`

## Likely questions

- Is each building still counted once per radius? Yes. `exposed` takes DISTINCT (radius, osm_type, osm_id, Postal Area) over `nearby` before counting, and the existing exposure tests, including the one-row-per-building test, pass unchanged.
- S16 made the CTEs NOT MATERIALIZED for index use, so why is `passing_set` MATERIALIZED now? A materialized CTE has no index, which removes the plan with the buildings on the outside. The only indexed path left is the probe of the building GiST index per hotspot and radius.
- Why is `passing` still NOT MATERIALIZED? `buffer_union` relies on its own inlined scan, which keeps the order of the buffers it unions and so the dwellings figures. The publish SQL also copies `passing` word for word.
- Does the plan depend on statistics or on the number of dates loaded? No. The row estimate for `passing` stays near 1 whatever the statistics, and that only favours the probe. The cost follows the date's passing hotspots and the buildings near them, not the building table size or the dates loaded.
- Is materializing `nearby` a memory risk? The old `hit` CTE already enumerated the same matches. A tuplestore spills to disk past `work_mem`.
- Why keep `analyze_hotspots`? It is cheap, it gives the other parts of the plan real estimates, and removing it is out of scope.
- What does this mean for st-694b? It compares the production form, now this indexed form, with the dissolved-buffer form.
- When does it take effect? When main is next shipped with `deploy/ship.sh`, by the orchestrator after merge. Nothing is shipped by this change.
