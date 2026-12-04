# 54 The abs_exposed sort no longer spills to disk

## What changed

- `src/fire_exposure/sql/transforms/exposure_daily.sql`:
  - New CTE `abs_share AS MATERIALIZED`. It holds one row per (radius, mesh block) with `radius_m`, `poa_code_2021`, `mb_code_2021` and `dwellings_exposed`, which is the mesh block's dwellings times its share inside the dissolved buffer, with the same `CASE`, filters and joins as before.
  - `abs_exposed` now sums that number per Postal Area: `sum(a.dwellings_exposed ORDER BY a.mb_code_2021)::double precision`, grouped by radius and Postal Area, with the same `> 0` filter.
  - Unchanged: `radius`, `passing`, `passing_set`, `buffer_union`, `nearby`, `exposed`, `hit`, `counted`, the final SELECT and the parameters. The header comment explains why the CTE is MATERIALIZED and cites the research note.
- `tests/exposure_plan_helpers.py`: `sorts_keyed_on` finds the sort nodes keyed on a column, `geometry_outputs` lists the geometry columns and union expressions a node outputs, and `explain_exposure` can run `EXPLAIN (VERBOSE)`.
- `tests/test_exposure_plan.py::test_exposure_plan_sorts_no_geometry_for_the_dwellings_sum`: no sort keyed on `poa_code_2021` or `mb_code_2021` outputs `m.geom` or the dissolved buffer, and a sort keyed on `mb_code_2021` still exists.
- `tests/test_exposure_dwellings.py::test_dwellings_sum_follows_mesh_block_code_order`: twelve mesh blocks of one Postal Area, inserted in reverse code order, whose shares add to different floats in code order and in reverse order. The test requires `abs_dwellings_exposed` to equal the code-order sum exactly.
- `docs/research/2026-12-04-abs-exposed-sort-spill.md` (new): cause, options weighed, the change, exactness, the equivalence diff with its script, the timings with their script, and the plans.
- Nothing is shipped and nothing changed on luminosity. The change reaches luminosity only through a later `deploy/ship.sh` run from main.

## Why

- On 2026-11-17 (4294 passing hotspots) the `abs_exposed` branch took 4.1 to 5.8 s per warm run in the st-845d timings, 74 to 84 percent of the statement. It was an Incremental Sort that spilled about 419 MB to disk, and its run-to-run range was larger than the saving of st-845d.
- Cause: an ordered aggregate evaluates its argument after its input sort. The argument held `m.geom` and the dissolved buffer, so every sorted row carried a mesh block polygon and a copy of the buffer. Computing the numbers first, in a materialized CTE, leaves four narrow columns in the sort.
- Results on luminosity on 2026-12-04, against the release in production (`c238c99`, which lacks st-845d):
  - AC1: no spill in the three counted new runs on 2026-11-17. Production and the st-845d form (`main`) show a 419,328 kB peak in every counted run.
  - AC2: median Execution Time 4077.3 ms against 5455.0 ms on 2026-11-17, and 3412.0 ms against 11247.2 ms on 2021-02-02. Against `main`, which isolates this change, new is 771.5 ms lower on 2026-11-17 (three runs each, with overlapping ranges) and 14.6 ms lower on 2021-02-02.
  - AC3: 382 dates compared (365 season dates and 17 NRT dates), 40,355 rows on each side, 0 differing rows in every column, identical ordered lists and equal digests on every date.
- Local gates on 2026-12-04: `uv run pytest -q` 1146 passed, 1 skipped, 3 deselected; ruff and mypy clean.

## How to check

- The two new tests. They need Colima running and `scripts/db-up`.

```
uv run pytest -q tests/test_exposure_plan.py -k dwellings_sum
uv run pytest -q tests/test_exposure_dwellings.py -k code_order
```

  Expect `1 passed, 5 deselected` for the first and `1 passed, 8 deselected` for the second.
- Red run, against the SQL before the change. Expect `1 failed, 5 deselected`, with `assert ['(st_unaryun...))', 'm.geom'] == []` at `tests/test_exposure_plan.py`: the sort carries `m.geom` and an `st_unaryunion` expression. The last command restores the new SQL.

```
git show 46802e7:src/fire_exposure/sql/transforms/exposure_daily.sql > src/fire_exposure/sql/transforms/exposure_daily.sql && uv run pytest -q tests/test_exposure_plan.py -k dwellings_sum; git checkout -- src/fire_exposure/sql/transforms/exposure_daily.sql
```

  The checkout restores the committed file, so run this only once the new SQL is committed.
- Gates: `uv run pytest -q` (1146 passed, 1 skipped, 3 deselected; about 45 minutes) and `uv run ruff check && uv run ruff format --check && uv run mypy` (all clean).
- `scripts/scan-identity` exits 1 and prints the same 8 lines as before this story, all under `stories/` (a home path in st-445e, st-6527, st-845d, st-a4a6 and st-ae73). Nothing comes from `docs/`, `src/` or `tests/`.
- Luminosity diff, read-only. Save the `diff.py` block from `docs/research/2026-12-04-abs-exposed-sort-spill.md` as `diff.py`, then run from the repo root. The arguments are `date:building_version` pairs. The `\$(...)` is escaped so that the remote shell finds the code container by its compose labels.

```
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n'); ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 2026-11-17:1 2021-02-02:1" < diff.py
```

  Expect one `META` line, then one JSON line per date, each with `"differing_rows": 0`, `"identical_lists": true` and equal `digest_prod` and `digest_new`. The `sql_sha256` in each line shows `new` as `d65e3fb3...`. The script exits with code 4 and prints a `SHA` line if either file differs from the expected sha256, which will be the case once this change has been shipped.
- Luminosity timings, read-only. Save the `explain.py` block from the research note as `explain.py`, then run it once per date and form, with `prod`, `main` or `new` as the third argument from the end:

```
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n'); MAIN=$(git show 46802e7:src/fire_exposure/sql/transforms/exposure_daily.sql | base64 | tr -d '\n'); ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 -e MAIN_SQL_B64=$MAIN \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 2026-11-17 new 1 sdb" < explain.py
```

  Expect the plan, then a `SUMMARY` line. For `new` on 2026-11-17, `execution_ms` is near 4077 and the plan has no `external merge` line and no `temp read` or `written` in the Buffers lines. For `prod`, `execution_ms` is near 5455 and the Incremental Sort shows `Pre-sorted Groups: 2  Sort Method: external merge  ... Peak Disk: 419328kB`.
- Window rules for both luminosity commands. Run only outside 01:50Z to 04:30Z (the daily refresh) and 15:20Z to 16:10Z (the backup), and with no Dagster run active. Both scripts print `GUARD` and exit with code 3 otherwise. Never interrupt anything else on the host. The diff over all 382 dates took about 23 minutes in one run window.

## Likely questions

- Why not raise `work_mem`? The sort needs more than its 419 MB peak to stay in memory, the size grows with the hotspot count, and `shared_buffers` is 512MB on a host that runs other services. No setting is changed.
- Why does MATERIALIZED matter? Without it the planner inlines the CTE and the plan goes back to the base shape, with the Incremental Sort carrying `m.geom` and the union again. The local plan test shows that, and the test fails on the SQL without the keyword. `enable_presorted_aggregate` off does not fix it either: the sort is then keyed on (radius, Postal Area) and still carries the geometry.
- Is it bit-identical? By construction yes: the terms are the same `float8` expressions and `sum(float8)` adds them one by one in `mb_code_2021` order, which is a total order inside a (radius, Postal Area) group because `mb_code_2021` is the key of `ref.mesh_block`. The code-order test guards the order. The residual risk is that GEOS predicates are evaluated in a different row order, with prepared or unprepared geometries, and the diff covers that: 0 differing rows in 40,355 rows on 382 dates.
- Why compare with production, which lacks st-845d, and what does `main` show? AC2 names the release in production at measurement time. That release is `c238c99`, before st-845d, so `new` carries both changes. The `main` form (st-845d without this change) isolates this one. On 2026-11-17 main is 606.2 ms below prod and new is a further 771.5 ms below main. On 2021-02-02 new and main are within 14.6 ms, because with 517 hotspots the abs branch takes about 0.3 s in every form. Three runs per form is thin: one new run (5103.2 ms) was slower than the fastest main run (4782.7 ms).
- Does the disk load explain the old variance? Not by these measures. The disk was busy throughout (`some avg10` of 13 to 52 percent on `/proc/pressure/io` during the 2026-11-17 set), but across three runs per form the correlation of Execution Time with the per-statement IO stall share was +0.91 for prod, +0.99 for main and -0.79 for new, so there is no consistent link. The spilling statements wrote only 4.6 to 95.3 MB to the device against a 419 MB temp file. The 1.7 s abs-branch spread of the st-845d runs did not reappear: it was 0.40 s over the three counted production runs.
- What is left in the abs branch on 2026-11-17? About 3.1 s of geometry work that `abs_share` still does: the union per radius (about 1.4 s) and `ST_Covers` and `ST_Intersection` over about 2,500 candidate mesh blocks per radius. This story removes the spill and the wide sort, not that work.
- What do `abs_share` and the `ORDER BY` cost in rows? 7,593 rows on 2026-11-17 and 1,137 on 2021-02-02. The sort over them is a quicksort in 608kB and 111kB.
- Why is whole-plan temp still yes on 2021-02-02? `CTE nearby` writes its 1,347,552 rows to a temporary file in every form. It is not in the abs subtree, and AC1 is about 2026-11-17 and the abs branch.
- Will shipping add history versions? No. The output is identical, and history appends only when the content hash changes.
- When does it take effect? On a later `deploy/ship.sh` run from main after merge. Shipping is not part of this story, and once it is done `diff.py` exits with code 4 because the deployed sha256 changes.
- Why does `scripts/scan-identity` print 8 lines? They are the existing hits in `stories/` files. None is from this story.
