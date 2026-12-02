# 51 Exposure query joins mesh blocks after DISTINCT

## What changed

- `src/fire_exposure/sql/transforms/exposure_daily.sql`:
  - `version_building` no longer LEFT JOINs `ref.mesh_block`. It selects `b.mb_code_2021`.
  - `nearby` is still MATERIALIZED and holds the same `ST_DWithin` pairs. It carries `mb_code_2021` in place of `poa_code_2021`.
  - `exposed` takes `DISTINCT radius_m, osm_type, osm_id, mb_code_2021` over `nearby`, then LEFT JOINs `mesh_block` once per distinct building and counts per radius and Postal Area.
  - `hit` takes `DISTINCT radius_m, mb_code_2021, hotspot_id` over `nearby`, then LEFT JOINs `mesh_block` and computes `count(DISTINCT hotspot_id)` per radius and Postal Area.
  - Unchanged: `radius`, `passing` (the publish SQL copies it word for word and tests extract it by regex), `passing_set`, `buffer_union`, `abs_exposed`, `counted`, the final SELECT and the parameters. The header comment explains the join order and cites the research note.
- `tests/exposure_plan_helpers.py`: two helpers. `cte_plan(plan, name)` finds the node whose `Subplan Name` is `CTE <name>`. `scanned_relations(plan)` lists every relation the plan reads.
- `tests/test_exposure_plan.py::test_exposure_plan_joins_mesh_block_outside_nearby`: the `CTE nearby` subtree reads no `mesh_block` and still probes the building GiST index, and the whole plan does read `mesh_block`.
- `tests/test_exposure.py`:
  - `test_building_between_inscribed_buffer_and_circle_counts[1000|5000|10000]`: a building at bearing pi/128 from the hotspot and distance r - 0.05 m. The test asserts that `ST_DWithin` is true and that `ST_Intersects` is false with `ST_Buffer(h, r)` and with `ST_Buffer(h, r, 'quad_segs=32')`, then that the building is counted at r and at every larger radius.
  - `test_hotspot_near_two_mesh_blocks_of_one_postal_area_counted_once`: two buildings in two mesh blocks of Postal Area 6001 and one hotspot. It expects 2 buildings and 1 hotspot at every radius.
- `docs/research/2026-11-28-exposure-join-order.md` (new): the change, the dissolved form rejected for dense dates, the equivalence diff on luminosity with its script, the timings with their script, and the plans.
- `docs/research/2026-11-23-exposure-query-plans.md`: a pointer under the title and after the Decision section. The measurements are unchanged.
- Nothing is shipped. The change reaches luminosity only through a later `deploy/ship.sh` run from main.

## Why

- On 2021-02-02 the per-match `mesh_block` join took about 5.9 s of the 8.0 s that `nearby` took. `nearby` held 1,347,552 matches for 10,773 distinct buildings, and the `mesh_block_pkey` probe ran once per match.
- The dissolved-buffer form was rejected. On 2026-11-17 (4294 passing hotspots) the prototype timed 6022 to 6687 ms for its inexact lower bound and 8823 ms for an exact form, against a production full SELECT median of 5562 ms. The pair form with the join after DISTINCT timed 4326 to 5654 ms. The union of 12,882 buffers alone costs 1.25 to 1.84 s, while production's whole building count on that date costs about 1.16 s. These figures are as recorded on the board on 2026-11-23, because the prototype outputs were not kept.
- The pair form is exact by construction. It uses the same `ST_DWithin` pairs as production, a building has one `mb_code_2021` (the primary key of `ref.building` includes version, type and id), and `mb_code_2021` is the primary key of `ref.mesh_block`, so the Postal Area is a function of the mesh block code.
- Results:
  - AC2: 380 dates compared (365 season dates and 15 NRT dates), 40,190 rows on each side, 0 differing rows in every column, identical ordered row lists and equal digests on every date.
  - AC4, amended by the project owner on 2026-12-02 to judge the changed branch (the Merge Left Join over `exposed` and `hit`): the median falls from 12274.5 ms to 4014.5 ms on 2021-02-02 (3.06 times faster) and from 1186.7 ms to 1007.2 ms on 2026-11-17 (1.18 times faster, 15.1 percent shorter).
  - The whole-statement medians are reported, not judged: 12650.2 ms to 4570.2 ms on 2021-02-02, and 5648.7 ms to 6457.9 ms on 2026-11-17.

## How to check

- Plan test: `uv run pytest -q tests/test_exposure_plan.py` gives `5 passed`. Needs Colima running and `scripts/db-up`.
- Exactness tests: `uv run pytest -q tests/test_exposure.py -k "inscribed or two_mesh_blocks"` gives `4 passed`.
- Red run, against the SQL before the change. Expect `1 failed, 4 deselected`, with `assert 'mesh_block' not in {'building_v1', 'mesh_block'}` at `tests/test_exposure_plan.py:85`. The last command restores the new SQL.

```
git show 8cc7c5c:src/fire_exposure/sql/transforms/exposure_daily.sql > src/fire_exposure/sql/transforms/exposure_daily.sql && uv run pytest -q tests/test_exposure_plan.py -k outside_nearby; git checkout -- src/fire_exposure/sql/transforms/exposure_daily.sql
```

- Gates: `uv run pytest -q` (about 1140 passed, 1 skipped, 3 deselected) and `uv run ruff check && uv run ruff format --check && uv run mypy` (all clean).
- `scripts/scan-identity` exits 1 and prints 7 lines, all from files under `stories/`. This is the baseline from st-445e, st-6527, st-a4a6 and st-ae73, and nothing comes from `docs/` or `src/`.
- Luminosity diff, read-only. The commands find the code container by its compose labels; the `\$(...)` is escaped so the remote shell runs the lookup. Save the `diff.py` block from `docs/research/2026-11-28-exposure-join-order.md` as `diff.py`, then run it from the repo root:

```
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n'); ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 1 2021-02-02 2026-11-17" < diff.py
```

  Expect one `META` line, then two JSON lines, each with `"differing_rows": 0` and `"identical_lists": true`. After st-845d has been shipped the command exits with code 4 and prints a `SHA` line, because the deployed file then has the new sha256.
- Luminosity timings, read-only. Save the `explain.py` block from the research note as `explain.py`, then run it once per date and form, with `prod` or `new` as the last argument:

```
B64=$(base64 -i src/fire_exposure/sql/transforms/exposure_daily.sql | tr -d '\n'); ssh luminosity "docker exec -i -e NEW_SQL_B64=$B64 \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=code) /app/.venv/bin/python -I - 2026-11-17 new" < explain.py
```

  Expect the plan, then a `SUMMARY` line with `execution_ms` near the figures in the note. Run only outside 01:50Z to 04:30Z and with no Dagster run active. The script prints `GUARD` and exits with code 3 otherwise.

## Likely questions

- Why not the dissolved buffer? On the dense date 2026-11-17 it was slower than production. The union of 12,882 buffers costs more than production's whole building count, the exact form needs a second union or a recheck of every candidate, `hotspots` needs the pair enumeration anyway, and the cost estimate triggers about 1.3 s of JIT. The project owner approved keeping the pair form on 2026-11-28.
- Is it exact? Yes. The pairs are the same `ST_DWithin` pairs, so no buffer approximation enters the counts. The diff found 0 differing rows in 40,190 rows on 380 dates. The inscribed-buffer test guards the case an approximation would miss.
- Why does `hit` take DISTINCT over (radius, mb_code, hotspot)? It shrinks the rows before the join, from one per match to one per hotspot and mesh block. `count(DISTINCT hotspot_id)` per Postal Area then collapses two mesh blocks of one Postal Area that share a hotspot, which the two-mesh-block test covers.
- What about a NULL or unknown `mb_code_2021`? The LEFT JOIN gives a NULL `poa_code_2021`, as before, and the caller still counts it as unassigned. The diff had 216 such rows in production and the new SQL returned the same ones.
- Why is the whole statement slower on 2026-11-17 in median? The unchanged `abs_exposed` branch has an identical plan in both forms, takes 4.1 to 5.8 s, and has an Incremental Sort that spills about 419 MB. Its run-to-run spread, 1.7 s in production and 1.3 s in new, is larger than the 179.5 ms saved on the changed branch. The new statement was slower in median but ran from 5.5 to 7.8 s against 5.3 to 7.1 s, and the ranges overlap.
- Was AC4 changed after the result? Yes. The original AC4 compared whole-statement medians and failed on 2026-11-17 (6457.9 ms against 5648.7 ms) in the 2026-11-28 timings. On 2026-12-02 the project owner amended it to judge the changed branch, for the reason in the previous answer. The amendment came after the result was known, and the research note says so. Follow-up story st-970e covers the spill.
- Why is the gain 3 times on 2021-02-02 but only 15 percent of the branch on 2026-11-17? On 2021-02-02 there are 125 matches per distinct building (1,347,552 against 10,773), so the per-match join was the cost. On 2026-11-17 there are 1.4 (119,212 against 85,344), so `nearby` drops from about 923 ms to 379 ms but `exposed` then spends about 410 ms on 85,344 probes after DISTINCT.
- Will shipping add history versions? No. The output is identical, and history appends only when the content hash changes.
- When does it take effect? On a later `deploy/ship.sh` run from main after merge. st-f0bf ships st-1551 after this story closes. Shipping is not part of this story.
- Why is `passing` unchanged? The publish SQL copies it word for word and `tests/test_publish.py` extracts it by regex, and `buffer_union` relies on its own inlined scan.
- Why does `scripts/scan-identity` print 7 lines? They are the existing hits in `stories/` files (a home path in st-445e, st-6527, st-a4a6 and st-ae73). None is from this story, and no tracked file in `docs/` or `src/` matches.
