---
id: st-845d
title: Move the mesh_block join after DISTINCT in the exposure building count
type: feature
priority: P2
complexity: hard
depends_on: []
discovered_from: st-694b
touches: [src/fire_exposure/sql/transforms/exposure_daily.sql, tests/**, docs/walkthroughs/**, docs/research/**]
exclusive: false
created: 2026-11-23
updated: 2026-12-02
parked_complexity: hard
---

## Description

st-694b (docs/research/2026-11-23-exposure-query-plans.md) timed the building-count part of exposure_daily.sql on luminosity for 2021-02-02 (517 passing hotspots, release e8d95bb, read-only). The production form (st-38b3: MATERIALIZED passing_set and nearby, DISTINCT over building-GiST matches) had a median warm execution time of 9705 ms. The dissolved form had a median of 922 ms: per radius ST_UnaryUnion(ST_Collect(ST_Buffer(geom, r, 'quad_segs=32'))), then ST_Subdivide(geom, 256), then ST_Intersects with the building partition, DISTINCT per building. Its plans show about 560 to 600 ms of JIT compile. The design (section 6, Exposure definition) keeps the faster form by median warm time, so production should switch. Out of scope for st-694b, which is a measurement spike with no code change. Two things make this more than a copy. (1) Exactness: ST_Buffer is an inscribed polygon, so ST_Intersects with it can miss a building that ST_DWithin accepts at the circle edge. On 2021-02-02 quad_segs 8 differed in 8 of 22 Postal Area and radius rows and quad_segs 32 in 0, but one date does not prove equality. The switch needs a construction that is exact by design, for example a circumscribed or enlarged buffer as a prefilter followed by an ST_DWithin recheck against the passing hotspots, or it must show zero differences on every loaded date. (2) Other columns: exposure_daily.sql also returns hotspots (distinct passing hotspots within r of a counted building) and the ABS dwelling figures. The dissolved form gives only buildings_exposed, so the new SQL must still produce every output column with identical values. The change reaches luminosity only through deploy/ship.sh from a main commit; recomputing with identical output adds no history versions.

## Acceptance Criteria

- [ ] exposure_daily.sql counts buildings_exposed through a dissolved
- [ ] subdivided per-radius buffer and returns the same columns as before
- [ ] A read-only diff on luminosity of the new SQL against the current production SQL shows zero differing rows in every output column for every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current
- [ ] with the diff query and counts recorded in docs/research/
- [ ] The buildings_exposed construction is exact against ST_DWithin by design (for example an enlarged buffer prefilter plus an ST_DWithin recheck)
- [ ] and a unit test places a building just inside the radius between the inscribed polygon edge and the true circle and asserts it is counted
- [ ] EXPLAIN (ANALYZE
- [ ] BUFFERS) of the full new SELECT
- [ ] three warm runs
- [ ] has a lower median than the current production SELECT on 2021-02-02 and on 2026-11-17
- [ ] recorded in docs/research/
- [ ] uv run pytest -q passes and docs/walkthroughs/<NN>-dissolved-exposure-query.md exists with the H2 sections What changed
- [ ] Why
- [ ] How to check and Likely questions

## Implementation Plan

## st-845d plan: move the mesh_block join after DISTINCT in the exposure building count

The governing acceptance criteria are the five in the 2026-11-28 note, which apply option (a). Pointers were checked in the worktree `.worktrees/st-845d` (branch story/st-845d at 8cc7c5c, no commits of its own):
- The SQL is at `src/fire_exposure/sql/transforms/exposure_daily.sql`. It is identical at 8cc7c5c and at d6e082b, which is the release running on luminosity. Its sha256 is `5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec`, the same as `/app/src/fire_exposure/sql/transforms/exposure_daily.sql` inside `fire-exposure-code-1`.
- Luminosity has building version 1 only and the default profile only. mart.exposure_current covers 365 SP dates (2020-07-01 to 2021-06-30) plus 11 NRT dates (2026-11-17 to 2026-11-27), so the diff covers 376 dates as of today.
- The code container reaches the dagster DB at FIRE_EXPOSURE_DSN with the database name changed to `dagster`.
- Schedules in UTC: daily_refresh 02:17 daily, verify_dea 03:13 on Monday, osm_monthly 03:41 on the 3rd, sp_catchup 04:23 on Sunday. The backup timer runs at 02:30 Australia/Sydney, which is about 15:30Z.
- Walkthrough 51 is free.
- The `scripts/scan-identity` baseline is now 7 lines, all in `stories/` files. It is not 6.
- On local PostGIS 3.5.2 / GEOS 3.9.0, a point at bearing pi/128 and distance r - 0.05 m from a hotspot satisfies ST_DWithin. It intersects neither ST_Buffer(h, r) nor ST_Buffer(h, r, 'quad_segs=32') for r = 1000, 5000 and 10000. The first buffer vertex is due east.
- In an EXPLAIN JSON plan, a materialized CTE appears as `"Subplan Name": "CTE <name>"`.

### Design (exact by construction)
- `version_building` drops its LEFT JOIN to `ref.mesh_block` and carries `b.mb_code_2021`.
- `nearby` stays MATERIALIZED with the same ST_DWithin pairs. It carries `mb_code_2021` instead of `poa_code_2021`.
- `exposed` takes `DISTINCT radius_m, osm_type, osm_id, mb_code_2021` over nearby. It then LEFT JOINs `ref.mesh_block` once per distinct building and counts per (radius, poa).
- `hit` takes `DISTINCT radius_m, mb_code_2021, hotspot_id` over nearby. It then LEFT JOINs mesh_block and computes `count(DISTINCT hotspot_id)` per (radius, poa).
- The following are unchanged: passing (copied word for word by the publish SQL and extracted by regex in tests), passing_set, buffer_union, abs_exposed, counted, the final SELECT and the parameters.
- Why this is exact: ref.building has PK (version_id, osm_type, osm_id), so a building has exactly one mb_code. mesh_block has PK mb_code_2021, so the Postal Area is a function of mb_code. A NULL or missing mb_code gives a NULL poa, as before.

### Steps
1. **Tests and SQL (local, task A).**
   - `tests/exposure_plan_helpers.py`: add `cte_plan(plan, name)` and `scanned_relations(plan)`.
   - `tests/test_exposure_plan.py`: add `test_exposure_plan_joins_mesh_block_outside_nearby`. It proves the join order. It is red before the change (the `CTE nearby` subtree scans mesh_block) and green after. It also checks that nearby still probes the building GiST index.
   - `tests/test_exposure.py`: add `test_building_between_inscribed_buffer_and_circle_counts[1000|5000|10000]` for AC3. It asserts the precondition (inside the true circle, outside the quad_segs 8 and 32 polygons), then that the building is counted at r and larger radii. It passes before and after, so it is a guard.
   - `tests/test_exposure.py`: add `test_hotspot_near_two_mesh_blocks_of_one_postal_area_counted_once`. It proves that `hit` dedups hotspots across mesh blocks of one Postal Area: 2 buildings, 1 hotspot.
   - Edit the SQL and its header comments. Run the full gates and commit.
2. **Timings on luminosity (task C, read-only).** Use `explain.py` from the scratchpad. Run EXPLAIN (ANALYZE, BUFFERS) of the full prod and full new SELECT on 2021-02-02 and 2026-11-17: one warm-up run per form, then three interleaved warm runs. The AC4 gate is that the new median is lower than the prod median on both dates. If it fails, stop and escalate.
3. **Diff on luminosity (task B, read-only, long).** Use `diff.py` with a resumable driver. For every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current, run both statements in one REPEATABLE READ READ ONLY transaction, then compare all six columns exactly. The AC2 gate is zero differing rows. If any date differs, stop and escalate.
4. **Docs (task D).**
   - New `docs/research/2026-11-28-exposure-join-order.md`. It records the dissolved form as rejected for dense dates, with the 2026-11-23 figures, plus the diff script and counts, the timings and the median-run plans.
   - A superseded pointer in `docs/research/2026-11-23-exposure-query-plans.md`.
   - `docs/walkthroughs/51-exposure-query-join-order.md` with H2 sections What changed, Why, How to check and Likely questions.
   - Full gates and commit.

### Hand-off files
All hand-off files are in `/private/tmp/claude-501/-Users-jarrodbaker-Documents-bushfire-exposure/aa99207d-a6c3-47a1-93b3-bec9114567e6/scratchpad/st-845d/`:
- `task-a.md`, `red-run.txt`
- `explain.py`, `timings/*.txt`, `timings.json`, `timings.md`
- `diff.py`, `diff-dates.txt`, `diff.jsonl`, `diff-summary.json`, `diff-summary.md`

### Out of scope
- `deploy/ship.sh`, any write on luminosity, Dagster runs and stack restarts.
- The design doc, the ops-log and the stories/ board files.

## Implementation Notes

- 2026-11-23T14:11:43.032Z: The CLI split the --ac values at commas, so the checkbox list above is fragmented. The five acceptance criteria as filed are: (1) exposure_daily.sql counts buildings_exposed through a dissolved, subdivided per-radius buffer and returns the same columns as before. (2) A read-only diff on luminosity of the new SQL against the current production SQL shows zero differing rows in every output column for every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current, with the diff query and counts recorded in docs/research/. (3) The buildings_exposed construction is exact against ST_DWithin by design (for example an enlarged buffer prefilter plus an ST_DWithin recheck), and a unit test places a building just inside the radius between the inscribed polygon edge and the true circle and asserts it is counted. (4) EXPLAIN (ANALYZE, BUFFERS) of the full new SELECT, three warm runs, has a lower median than the current production SELECT on 2021-02-02 and on 2026-11-17, recorded in docs/research/. (5) uv run pytest -q passes and docs/walkthroughs/<NN>-dissolved-exposure-query.md exists with the H2 sections What changed, Why, How to check and Likely questions. Evidence: docs/research/2026-11-23-exposure-query-plans.md (st-694b).
- 2026-11-28T05:06:30.808Z: 2026-11-28 Jarrod approved option (a). These acceptance criteria supersede the five restated in the 2026-11-23 note; the checkbox list above is kept only because the CLI cannot rewrite it. (1) exposure_daily.sql keeps the production ST_DWithin pair form for buildings_exposed and hotspots, moves the mesh_block join after the DISTINCT over building matches, and returns the same columns as before. (2) Unchanged: a read-only diff on luminosity of the new SQL against the current production SQL shows zero differing rows in every output column for every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current, with the diff query and counts recorded in docs/research/. (3) The construction stays exact against ST_DWithin because it uses the same pairs as production; a unit test places a building just inside the radius, between the inscribed buffer polygon edge and the true circle, and asserts it is counted; and the research note records the dissolved-buffer form as rejected for dense dates with the timings in the 2026-11-23 park question. (4) Unchanged: EXPLAIN (ANALYZE, BUFFERS) of the full new SELECT, three warm runs, has a lower median than the current production SELECT on 2021-02-02 and on 2026-11-17, recorded in docs/research/. (5) Unchanged except the slug: uv run pytest -q passes and docs/walkthroughs/<NN>-exposure-query-join-order.md exists with the H2 sections What changed, Why, How to check and Likely questions. The change reaches luminosity only through a later deploy/ship.sh run, which is not part of this story.
- 2026-11-28T08:15:13.749Z: build-flow wf_d2120f69-517 blocked at task C (AC4 timing). Task A done and reviewed clean, uncommitted in the worktree. See the park question.
- 2026-11-28T08:16:24.954Z: AC4 timing result, 2026-11-28 (luminosity, release d6e082b, building version 1, default profile, one complete set per date, no guard trips). New SQL sha256 93c14f4967126b1f47dcc8c71a53d958b14b9cea99818ac5a8d7c944f98b9627, prod 5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec.
Whole-statement Execution Time, runs 1 to 3: 2021-02-02 median prod 12650.2 ms vs new 4570.1 ms (pass). 2026-11-17 prod 5317.8 / 5648.7 / 7069.9 ms (median 5648.7) vs new 6457.9 / 7799.3 / 5551.9 ms (median 6457.9) (fail).
On 2026-11-17 the changed branch (Merge Left Join over exposed and hit) took prod 1126.0 / 1260.2 / 1186.7 ms vs new 1007.2 / 941.7 / 1018.6 ms, so new is faster in every run. nearby drops from about 1005 ms to 379 ms; exposed then spends about 410 ms on 85,344 mesh_block probes after DISTINCT. Matches are only 1.4x distinct buildings on this date (119,212 vs 85,344) against 125x on 2021-02-02.
The unchanged abs_exposed branch took prod 4132.6 / 4340.2 / 5827.4 ms vs new 5401.1 / 5759.3 / 4481.1 ms, with an identical plan in both forms (Incremental Sort spilling about 419 MB). Its spread is larger than the whole saving, so it decides the medians. JIT 67 to 103 ms in both forms. Filed st-970e for the spill.
State: task A committed on story/st-845d as fd323fa (1140 passed, 1 skipped, 3 deselected; lint and mypy clean; scan-identity 7 baseline lines). AC2 diff and the docs (tasks B and D) have not run. No SQL change was made after timing and the criterion was not relaxed.
- 2026-12-02T02:00:40.481Z: Jarrod approved option (a) on 2026-12-02. AC4 now reads: from the same three-run sets on 2021-02-02 and 2026-11-17, the median actual total time of the changed branch (the Merge Left Join over exposed and hit) is lower for the new SQL than for production. Whole-statement Execution Times are still reported, but they are not judged. This supersedes AC4 in the 2026-11-28 note. The 2026-11-28 runs are the measurement and need no re-timing unless the production exposure SQL has changed. ACs 1, 2, 3 and 5 are unchanged.

## Questions

- 2026-11-23T15:45:25.239Z: AC4 (the full new SELECT has a lower median than production on 2026-11-17) cannot be met together with AC1 (dissolved, subdivided buffer) and AC3 (exact by design). Which way should the story go?

**What I measured.** All runs were read-only EXPLAIN (ANALYZE, BUFFERS) on luminosity, 2026-11-23 15:40Z to 16:05Z, default profile, building version 1. No Dagster run was active and nothing was written. Statements and outputs are in /tmp/st845d-plan.

| Form | 2026-11-17 (4294 passing) | 2021-02-02 (517 passing) |
|---|---|---|
| Production full SELECT | 5562, 5646, 4936 ms (median 5562) | 11613 ms (st-694b) |
| Dissolved lower bound, shared union | 6022, 6185, 6687 ms (about 1.33 s JIT per run) | 5483 ms |
| Dissolved with its own quad_segs-32 union plus pair-based hotspots | 8823 ms | 6621 ms |
| Production pair form, mesh_block joined after DISTINCT | 5654, 4326, 4846, 4441 ms | 3495, 3036 ms |

The lower bound is not exact. It reuses the existing ABS buffer_union, applies ST_Subdivide 256 and a plain ST_Intersects, and computes hotspots from pairs. The last row is exact because it uses the same ST_DWithin pairs as production.

**Why the dissolved form loses on 2026-11-17.**
- The per-radius union of 12,882 buffers costs 1.25 s at quad_segs 8 and 1.84 s at quad_segs 32.
- Production's whole building count on that date costs about 1.16 s (119,212 pairs, 485 ms of probes).
- The ABS step takes 3.9 s and is the same in both forms.
- Exact by design needs a second, shrunk inner union (another 1.25 to 1.84 s) or a recheck of every candidate.
- The hotspots column needs a pair enumeration either way.
- The dissolved cost estimate also triggers JIT inlining and optimisation, about 1.3 s.

**Options:**
- (a) Rewrite AC1 and AC3 as "move the mesh_block join after DISTINCT in the production pair form" and keep AC2, AC4 and AC5. The research note would record the dissolved form as rejected for dense dates, with these figures.
- (b) Keep the dissolved form and drop or relax AC4 for 2026-11-17, accepting slower dense NRT dates.
- (c) Close st-845d as won't-do.

Orchestrator note: the timings above match the saved EXPLAIN outputs (spot-checked). Option (a) is the recommended route. The pair form with the mesh_block join after DISTINCT uses the same ST_DWithin pairs as production, so it is exact by construction, and it was faster on both dates in these prototype runs (2021-02-02 about 3.0 to 3.5 s against 11.6 s; 2026-11-17 median of four runs about 4.6 s against 5.56 s). Its AC4 medians from three warm runs and the 371-date diff still need to be measured. To proceed with (a), (b) or (c), rewrite the ACs (or say which) and unpark st-845d.
- 2026-11-28T08:16:25.035Z: AC4 as written fails on 2026-11-17: whole-statement median 6458 ms new vs 5649 ms prod. 2021-02-02 passes (4570 vs 12650 ms). The changed branch (nearby, exposed and hit) is faster in all six timed runs, by 120 to 320 ms on 2026-11-17, but the unchanged abs_exposed branch (4.1 to 5.8 s, a 419 MB sort spill, now st-970e) varies by more than the whole saving. Figures are in the 2026-11-28 note. Options: (a) amend AC4 to compare the median time of the changed branch (the Merge Left Join over exposed and hit) in the same three-run sets, which the existing runs pass on both dates; (b) amend AC4 to a paired design, for example ten interleaved prod and new runs per date judged on the whole-statement median, which may still not separate a 180 ms effect from the abs_exposed noise; (c) accept the 2026-11-17 result as within abs_exposed noise and continue to the AC2 diff and docs; (d) won't do. Recommendation: (a). Note that it changes the criterion after the result is known. Task A is committed as fd323fa; resuming runs tasks C (if re-timed), B and D.
