---
id: st-38b3
title: Make the exposure transform use an indexed plan for every date
type: bug
priority: P1
complexity: hard
depends_on: [st-5424]
discovered_from: st-a4a6
touches: [src/fire_exposure/sql/transforms/exposure_daily.sql, src/fire_exposure/exposure.py, tests/**, docs/ops-log.md, docs/walkthroughs/**]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---
## Description

The exposure transform (`src/fire_exposure/sql/transforms/exposure_daily.sql`, run by `compute_exposure` in `src/fire_exposure/exposure.py`) takes an unindexed plan whose cost is every building times every passing hotspot of the date. Found in st-a4a6 on luminosity on 2026-11-22.

- **Timing.** 2021-02-02 run alone: exposure step 229 s for 533 hotspots. The first 2020-07 dates of the main backfill (2 concurrent runs): 516 to 963 s each. That is about 1 s per passing hotspot at 2 concurrent runs (about 0.5 s aggregate on the 1-CPU postgis container) plus about 35 s fixed per date.
- **Statistics were fresh.** st-5424's fix had run: `core.hotspot` last_analyze 13:43:39Z, after the slice commit, and the date's index scan was estimated at 533 rows.
- **Plan.** A plan-only `EXPLAIN` estimates the passing-hotspot filter (type, instrument, confidence, static mask) at 1 row. The planner then runs a Nested Loop Semi Join over every building partition row and radius (388631 x 3) with `st_dwithin` as an unindexed join filter. Neither `hotspot_geom_gist` nor the building partition GiST index is used in the exposed part.
- **Same shape on NRT data.** A plan-only `EXPLAIN` for 2026-11-19 (4063 hotspots) gave the same shape, although st-83f8 recorded the indexed plan for that date. So the cause recorded in docs/ops-log.md under "2026-11-22 Exposure plan for a newly loaded date" (no `pg_stats` entry for the new date) was not the whole cause, and `ANALYZE` after the slice commit does not restore the indexed plan.
- **Impact.** Each `daily_refresh` run for an NRT date with 2000 to 4400 hotspots takes 40 min or more. The 365-date st-a4a6 backfill projected at 35 to 90 h, so its queued runs were cancelled after 13 dates; st-a4a6 now depends on this story.
- **Out of scope for st-a4a6**, which is a live-load story that changes no code.

Candidate directions, not prescriptive: drive the exposed set from the date's passing hotspots (a `MATERIALIZED` CTE or an analyzed temp table) and probe the building partition GiST index (`ref.building_v<version>_geom_idx`) per hotspot and radius; or add extended statistics on the filter columns. The chosen form must not depend on statistics freshness or on how many dates are loaded. Results must be identical to the current form.

Evidence on luminosity is in the st-a4a6 load-checks directory (`~/projects/fire-exposure/load-checks/st-a4a6/`):

- `explain-2021-02-02.txt`, `evidence.md` and `steps-main-early.txt`.
- `explain.py`, which prints the plan for a date with the parameters `compute_exposure` passes.
- `steps.sql`, which gives per-step durations for a backfill id.

Spike st-694b (EXISTS against dissolved buffers) compares query forms. Its timings for the EXISTS form only mean something once this lands, so it depends on this story. Do not run `deploy/ship.sh` inside build-flow. The orchestrator ships main after `story done` merges this story.

## Acceptance Criteria

- [ ] A db-marked test builds a fixture with analyzed `core.hotspot` statistics where the passing-hotspot filter is underestimated, and asserts that the exposure plan for the date uses a GiST index scan on the building table or partition and no Nested Loop over every building with an unindexed `st_dwithin` join filter. It fails against the current SQL and passes after the change (red-green recorded in the walkthrough).
- [ ] The existing exposure tests pass unchanged, so mart results are identical for every fixture date and radius.
- [ ] Before the merge, a read-only check on luminosity runs the new form for 2021-02-02 and for the densest loaded NRT date. It shows zero differing rows against `mart.exposure_current` for every Postal Area and radius. `EXPLAIN (ANALYZE)` of the new form inside a rolled-back transaction runs 2021-02-02 at least 5 times faster than the 229 s recorded for the current form. Both plans, the timings and the method are in docs/ops-log.md.
- [ ] The docs/ops-log.md entry corrects the st-5424 entry: `ANALYZE` alone did not restore the indexed plan. It states that the fix takes effect when main is next shipped with `deploy/ship.sh`, and does not claim a ship that has not happened.
- [ ] `docs/walkthroughs/45-exposure-indexed-plan.md` exists (use the next free number if 45 is taken on main) with H2 sections What changed, Why, How to check, Likely questions.

## Implementation Plan

## st-38b3 plan: exposure transform drives from the passing hotspots and probes the building GiST index

### Verified state (worktree `.worktrees/st-38b3`, branch `story/st-38b3` at main `b9c5c24`)
- `src/fire_exposure/sql/transforms/exposure_daily.sql`: the `exposed` CTE is `version_building x radius WHERE EXISTS (passing ... ST_DWithin)`. The `hit` CTE (`passing x radius JOIN version_building ON ST_DWithin`) already probes the building GiST index.
- Cause, confirmed locally and on luminosity: the passing filter uses `upper(instrument)` and `lower(btrim(confidence))`. These expressions have no statistics and get default selectivity, so the planner estimates the filter at 1 row however fresh the statistics are. EXISTS keeps the buildings on the outside. PostgreSQL cannot unique-ify the inner side of a non-equality semi-join, so the plan becomes a Nested Loop Semi Join over 388631 x 3 building and radius rows against a Materialize of the hotspots, with `st_dwithin` as the join filter.
- Planner experiments in a scratch copy, not in the worktree:
  - Fixture: 20000 grid buildings, 3 or 10 old dates of 1000 hotspots, a new date with 500 hotspots, everything analyzed. The current SQL gives the bad plan. The proposed SQL gives a Bitmap Index Scan on `building_v<id>_geom_gist`.
  - st-5424's fixture with a 10000-hotspot new date: analyzed, the current SQL probes `hotspot_geom_gist` but seq-scans every building. Not analyzed, it gives the bad plan. The proposed SQL probes the building GiST index in both cases.
- With the proposed SQL in the scratch copy, every exposure, publish, checks and orchestration test passed (194, then 108 on the final text). The only failure was `test_hotspot_analyze.py::test_exposure_plan_for_new_date_uses_hotspot_geom_gist`, which asserts the old plan shape. It has to move and be rewritten.
- Plan-only `EXPLAIN` of the proposed SQL on luminosity, read-only: 2021-02-02, 2026-11-17 (4491 NRT slice rows) and 2020-07-15 all show `CTE nearby` as a Nested Loop over `CTE Scan on passing_set` (est 1 to 7 rows), probing `Bitmap Index Scan on building_v1_geom_idx`. None has a Seq Scan on `building_v1` or a st_dwithin join filter. The `buffer_union` and abs subplan is node-for-node the same as in the current plan.
- Constraints:
  - `tests/test_publish.py` extracts `passing AS NOT MATERIALIZED (...)` by regex, and the publish SQL copies it, so `passing` stays byte-identical.
  - `tests/test_exposure.py::test_transform_sql_percent_signs_are_placeholders` forbids `%` in comments.
  - No migration is needed.
  - Walkthrough 45 is free on main.

### Steps
1. **New test helpers** `tests/exposure_plan_helpers.py`:
   - Moved from `tests/test_hotspot_analyze.py`: `SENSOR`, `meta`, `make_rows`, `load_day`.
   - New fixture helpers: `add_grid_buildings` and `analyze_inputs`.
   - New: `transform_params`, which builds the parameters `compute_exposure` passes.
   - `EXPLAIN (FORMAT JSON)` helpers: `explain_exposure`, `estimated_passing_rows` (the transform's own passing CTE, extracted by the test_publish regex) and `estimated_date_rows`.
   - Plan predicates: `building_gist_indexes` (from `pg_indexes`), `probes_index`, `unindexed_dwithin_joins` (a Nested Loop whose Join Filter contains st_dwithin) and `seq_scanned_relations`.
2. **New test** `tests/test_exposure_plan.py`, written first and run red against the current SQL:
   - `test_exposure_plan_with_underestimated_filter_probes_building_gist[3-old-dates|10-old-dates]`. This is the AC1 test: analyzed statistics, a 500-hotspot new date, and preconditions that the date estimate is at least 250 while the passing estimate is at most 10. It asserts a GiST probe on the partition, no st_dwithin join filter and no Seq Scan of the partition. Red on the current SQL (`assert ['st_dwithin(...)'] == []`).
   - `test_exposure_plan_for_new_date_probes_building_gist_with_or_without_analyze[analyzed|not-analyzed]`. This replaces st-5424's two plan tests and proves the plan does not depend on statistics freshness. Red on the current SQL (Seq Scan on `building_v1`, or a st_dwithin join filter).
3. **`tests/test_hotspot_analyze.py`**: delete the two plan tests and their helpers, and import `SENSOR, make_rows, meta` from the new helper module. The three ANALYZE-behaviour tests keep their bodies unchanged.
4. **SQL change** in `src/fire_exposure/sql/transforms/exposure_daily.sql`:
   - Add `passing_set AS MATERIALIZED` (selects from `passing`) and `nearby AS MATERIALIZED` (`passing_set x radius JOIN version_building ON ST_DWithin`).
   - `exposed` counts `DISTINCT (radius, osm_type, osm_id, poa)` from `nearby`.
   - `hit` counts `DISTINCT hotspot_id` from `nearby`.
   - `passing`, `version_building`, `buffer_union`, `abs_exposed`, `counted` and the final SELECT are unchanged. Keeping `buffer_union` inlined on `passing` keeps the order of the buffers it unions, and so the abs figures.
   - The header comments are rewritten.
   - Green: the 4 plan tests pass, and every existing exposure test passes unchanged, so results are identical.
5. **Design doc** `docs/plans/2026-11-20-bushfire-exposure-design.md` line 117: "by semi-join" becomes deduplication by DISTINCT over the indexed matches.
6. **Walkthrough** `docs/walkthroughs/45-exposure-indexed-plan.md`, with H2 sections What changed, Why, How to check (including the recorded red and green output) and Likely questions.
7. **Read-only luminosity check** (batch 2):
   - Copy `explain.py` into `load-checks/st-38b3/`, add `check.py` (passing, compare and analyze modes, always in a rolled-back transaction) and scp the new SQL there.
   - Preconditions: no Dagster run in STARTED, STARTING, QUEUED or CANCELING; no other active exposure statement; outside 02:10 to 04:00Z; the mart is fresh against the slice `loaded_at`.
   - Compare 2021-02-02 and the densest NRT date by passing count against `mart.exposure_current`, using EXCEPT ALL both ways plus the `_HISTORY_HASH_SQL` checksum against the latest history version. Both must give 0 and 0 and an equal checksum.
   - Run `EXPLAIN (ANALYZE, BUFFERS)` 3 times for 2021-02-02 (median at most 45.8 s, which is 5x faster than 229 s) and once for the NRT date.
8. **`docs/ops-log.md`**:
   - Add a new entry "2026-11-22 Exposure transform probes the building index" covering symptom, correction of st-5424, fix, test, method, results, plan excerpts, timings and deployment ("takes effect when main is next shipped with `deploy/ship.sh`; it has not been shipped at the time of writing").
   - Add a correction bullet at the end of the st-5424 entry.
   - Add the luminosity commands and results to walkthrough 45.
9. **Gates**:
   - `uv run pytest -q`, which needs local PostGIS on 127.0.0.1:55432 (it is up) and takes about 12 min.
   - `uv run ruff check && uv run ruff format --check && uv run mypy`.
   - `scripts/scan-identity` prints only the baseline lines in `stories/st-445e...` and `stories/st-6527...`.
   - No commit, no edits to `stories/**` or `scripts/scan-identity`, no `deploy/ship.sh`.

### What each test proves
- `test_exposure_plan_with_underestimated_filter_probes_building_gist`: with fresh statistics and the passing filter underestimated, as on luminosity, the plan probes the building partition GiST index. It has no Nested Loop with an unindexed st_dwithin join filter and no seq scan of the building partition, with either 3 or 10 dates loaded. It fails on the current SQL.
- `test_exposure_plan_for_new_date_probes_building_gist_with_or_without_analyze`: the indexed plan holds whether or not `ANALYZE` ran after the load. The form does not depend on statistics freshness, which corrects st-5424's claim.
- The existing `tests/test_exposure*.py` (hand fixture, STRtree oracle, dwellings, history byte-identity), `tests/test_publish.py` and `tests/test_checks.py` pass unchanged. Mart rows are identical for every fixture date and radius.
- The three remaining `tests/test_hotspot_analyze.py` tests still prove that `ANALYZE` runs after commit, for unchanged and empty slices, and that a failure is logged and not raised.

## Implementation Notes

- 2026-11-22T17:14:36.915Z: Close-out repair (2026-11-22 17:15Z). story done integrated the work: commit cf76718 on story/st-38b3, merged to main as 8c17553 at 17:13Z after the gates passed (kit:verify before commit: 1025 passed, 1 skipped; ruff, format and mypy clean; scan-identity baseline only). The final status write then failed with 'illegal transition todo to done': the claim had been reclaimed to todo as a stale lease (claimed 15:25Z, no touch of this story for over an hour while build-flow and the gates ran), most likely by a doctor --fix in another worker session. Doctor's merged-self repair only covers in-progress stories, so this story is re-claimed (the new worktree branches from main, which already holds the work) and closed with story done --allow-empty. Luminosity results: 2021-02-02 (518 passing) 33/33 rows, 0 differing, checksum equal, EXPLAIN ANALYZE median 10.94 s (21 times faster than 229 s); 2026-11-17 (4357 passing) 114/114 rows, 0 differing, checksum equal, 5.44 s. Not shipped yet.
- 2026-11-22T17:35:22.283Z: Shipped and rerun (2026-11-22). deploy/ship.sh 32287f6 at about 17:29Z, no Dagster run active, no migrations to apply; code and postgis healthy, daemon and webserver up on image 32287f6. Rerun of 2021-02-02 as one-partition backfill stmibsxt (launched 17:33:50Z): SUCCESS, run 63 s, fetch 5 s, load 2 s, exposure_daily 15 s (was 229 s on the previous form, jfqimhwv). History versions for 2021-02-02 unchanged: 1 (max version_no 1); mart.exposure_current 33 rows; meta.run succeeded with git_sha 32287f6. The docs/ops-log.md entry says the fix has not been shipped at the time of writing; a later ops-log entry should record this ship.
