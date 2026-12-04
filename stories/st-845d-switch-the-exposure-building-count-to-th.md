---
id: st-845d
title: Move the mesh_block join after DISTINCT in the exposure building count
type: feature
priority: P2
complexity: hard
depends_on: []
discovered_from: st-694b
touches: [deploy/compose.yaml, deploy/ship.sh, docs/research/2026-11-23-exposure-query-plans.md, docs/research/2026-11-28-exposure-join-order.md, docs/walkthroughs/51-exposure-query-join-order.md, docs/walkthroughs/52-postgis-clean-restart.md, src/fire_exposure/sql/transforms/exposure_daily.sql, stories/st-1551-stop-deploy-ship-sh-restarts-from-killin.md, stories/st-845d-switch-the-exposure-building-count-to-th.md, stories/st-970e-stop-the-abs-exposed-sort-spilling-to-di.md, stories/st-f0bf-ship-st-1551-to-luminosity-and-verify-a.md, tests/exposure_plan_helpers.py, tests/test_deploy_config.py, tests/test_exposure.py, tests/test_exposure_plan.py]
exclusive: false
created: 2026-11-23
updated: 2026-12-04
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

## st-845d execution plan (2026-12-02): finish AC2, AC4 record, AC3 note and AC5 docs

The governing acceptance criteria are the five in the 2026-11-28 note, with AC4 as amended on 2026-12-02: compare the median actual total time of the changed branch (the Merge Left Join over exposed and hit), using the existing three-run sets. Whole-statement times are reported and not judged.

### Pointers verified on 2026-12-02 (worktree `.worktrees/st-845d`)
- Branch story/st-845d is clean at fd323fa, on base 8cc7c5c. main is at c238c99. Since 8cc7c5c, main has changed only `deploy/compose.yaml`, `deploy/ship.sh`, `tests/test_deploy_config.py`, `docs/walkthroughs/52-postgis-clean-restart.md` and `stories/` files. None of these overlaps the branch's 4 files, so no rebase is needed and story done merges the branch.
- fd323fa (task A, reviewed clean) holds all code and test work:
  - `src/fire_exposure/sql/transforms/exposure_daily.sql`:
    - `version_building` no longer joins mesh_block.
    - `nearby` carries `mb_code_2021`.
    - `exposed` and `hit` LEFT JOIN `ref.mesh_block` after their DISTINCT.
    - The header already cites `docs/research/2026-11-28-exposure-join-order.md`, so that exact filename must be created.
  - `tests/exposure_plan_helpers.py`: `cte_plan` and `scanned_relations`.
  - `tests/test_exposure_plan.py::test_exposure_plan_joins_mesh_block_outside_nearby`: proves the `CTE nearby` subtree scans no mesh_block, still probes the building GiST index, and that the plan reads mesh_block elsewhere. It was red before the change (`assert 'mesh_block' not in {'building_v1', 'mesh_block'}`).
  - `tests/test_exposure.py::test_building_between_inscribed_buffer_and_circle_counts[1000|5000|10000]` (AC3): places a point at bearing pi/128 and r - 0.05 m. It asserts the point is inside ST_DWithin and outside both the quad_segs 8 and quad_segs 32 ST_Buffer polygons, then asserts it is counted at r and above.
  - `tests/test_exposure.py::test_hotspot_near_two_mesh_blocks_of_one_postal_area_counted_once`: 2 buildings, 1 hotspot.
- SQL sha256 values:
  - Worktree `exposure_daily.sql`: 93c14f4967126b1f47dcc8c71a53d958b14b9cea99818ac5a8d7c944f98b9627.
  - main and d6e082b: 5bb40abb43cea7fc0c42c5e33599a4675ede3ac2ae43ee9d48590ec18dd061ec.
- Luminosity, read-only check at 2026-12-02T03:27Z:
  - `current` points to releases/d6e082b9440b2154df65beaea72d49f9d61b0503.
  - The code image is fire-exposure:d6e082b….
  - The deployed `/app/src/fire_exposure/sql/transforms/exposure_daily.sql` has sha256 5bb40abb…. Production SQL is unchanged, so the 2026-11-28 timings stand and no re-timing is needed.
  - The container has Python 3.12.16 and psycopg 3.3.9.
- Hand-off dir `/private/tmp/claude-501/-Users-jarrodbaker-Documents-bushfire-exposure/aa99207d-a6c3-47a1-93b3-bec9114567e6/scratchpad/st-845d/`:
  - Present: explain.py, summarise.py, timings/ (16 files: DATE-FORM-N, N=0 is the warm-up), timings.json, timings.md, timings-escalation.md, task-a.md, red-run.txt, full.txt.
  - No diff files exist yet.
  - `/tmp/st845d-plan` (the 2026-11-23 dissolved prototypes) is empty. The dissolved-form figures therefore survive only in the board's 2026-11-23 park question, and the note must cite them from there.
- Changed-branch times read from the saved plans. Each file has exactly one `Merge Left Join` with `Merge Cond: (… radius_m = n_1.radius_m)`.

  | Date | Form | Runs 1 to 3 (ms) | Median (ms) | Median run |
  |---|---|---|---|---|
  | 2021-02-02 | prod | 12274.541, 11926.901, 12707.625 | 12274.541 | run 1 |
  | 2021-02-02 | new | 4014.499, 3613.668, 4697.321 | 4014.499 | run 1 |
  | 2026-11-17 | prod | 1126.048, 1260.230, 1186.667 | 1186.667 | run 3 |
  | 2026-11-17 | new | 1007.170, 941.729, 1018.627 | 1007.170 | run 1 |

  Amended AC4 passes on both dates. On whole-statement time, 2026-11-17 is slower (new 6457.9 ms against prod 5648.7 ms). It is reported, not judged.
- `mart.exposure_current` has no product column. NRT dates are found through `core.hotspot_slice.product = 'NRT'` (migration 1001).
- No walkthrough 51 exists on the branch or on main. `docs/research/` holds only the 2026-11-23 note.
- `scripts/scan-identity` prints a 7-line baseline on the branch, all under `stories/`: st-445e:54, st-6527:17 three times, st-6527:33, st-a4a6:187 and st-ae73:32.
- Local Colima is running and `fire-exposure-testdb` is up.
- The design doc's lines 117 and 118 stay true (the production form is kept and the comparison is written up), so no design doc edit is needed.

### Steps

1. **Task B, AC2 diff on luminosity (read-only, long, batch 1).**
   - Preflight:
     - Release, image and deployed sha.
     - Building versions; pin the newest loaded version, expected 1.
     - The NRT date list: dates in `mart.exposure_current` outside 2020-07-01..2021-06-30, each checked against `core.hotspot_slice` for an NRT slice.
     - Write `diff-dates.txt` and `diff-dates.json`.
   - `diff.py` runs inside `fire-exposure-code-1`, streamed over ssh stdin, with the new SQL in `NEW_SQL_B64`.
     - It asserts both shas.
     - For each date it opens one REPEATABLE READ READ ONLY transaction (with `default_transaction_read_only=on` and `prepare_threshold=None`). Inside it runs the passing count, the deployed production SQL and the new SQL with the exact `compute_exposure` parameters, then rolls back.
     - It compares all 6 columns exactly, keyed by (poa_code_2021, radius_m), plus whole-list equality and digests.
     - For information only, it also compares the production rows that have a Postal Area against `mart.exposure_daily`.
     - Between dates it checks a guard: the 01:50Z to 04:30Z quiet window, active Dagster runs and other active exposure statements.
   - A resumable driver on lux runs diff.py in chunks of 20 dates and appends to `diff.jsonl`:
     - On a guard trip it sleeps 300 s.
     - It pauses at the hard deadline of 2026-12-03T01:45Z, which keeps clear of the osm_monthly tick at 03:41Z.
     - It stops when any date differs.
   - `diff_summary.py` writes `diff-summary.json` and `diff-summary.md`.
   - Gate: every listed date compared, 0 differing rows, 0 per-column differences and identical lists. Otherwise the task writes `diff-escalation.md` and stops.
2. **Task C, AC4 record from the saved plans (local, batch 1).**
   - `timings_branch.py` parses `timings/*.txt` for whole-statement Execution Time, changed-branch time, abs_exposed branch time, `CTE nearby` time and JIT.
   - It writes `timings-branch.json` and `timings-branch.md`.
   - Gate: the changed-branch median for new is below prod on both dates, and the figures match the expected values above.
3. **Task D, docs and gates (batch 2, after B and C pass).**
   - New `docs/research/2026-11-28-exposure-join-order.md` records:
     - The decision and the change.
     - The dissolved form rejected for dense dates, with the 2026-11-23 park-question table.
     - Exactness.
     - The AC2 diff: setup, diff.py verbatim, dates and counts.
     - AC4: explain.py verbatim, whole-statement and branch tables, and the amendment made after the result.
     - The 4 changed-branch median-run plans.
     - Limits.
   - A superseded pointer in `docs/research/2026-11-23-exposure-query-plans.md`.
   - New `docs/walkthroughs/51-exposure-query-join-order.md` with the H2 sections What changed, Why, How to check and Likely questions.
   - Gates: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, scan-identity printing only the 7 baseline lines, no em dashes, and the SQL sha unchanged.

### Rules for all tasks
- No commits; the orchestrator commits after review.
- No edit to `exposure_daily.sql` or any test. Any SQL edit, including a comment, changes the sha that the diff and timings are bound to.
- Luminosity is read-only:
  - No scp, mkdir or file writes there.
  - No DB writes, Dagster runs, restarts or `deploy/ship.sh`.
  - Never print FIRE_EXPOSURE_DSN.
- Tracked docs carry no absolute home path, IP, email or ssh username.
- Out of scope: `deploy/ship.sh`, the design doc, `docs/ops-log.md` and `stories/`.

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
- 2026-12-02T04:18:49.052Z: Lease heartbeat 2026-12-02T04:18:48Z: build-flow for tasks B, C and D still running.
- 2026-12-02T04:58:51.646Z: Lease heartbeat 2026-12-02T04:58:50Z: build-flow for tasks B, C and D still running.
- 2026-12-02T05:38:55.025Z: Lease heartbeat 2026-12-02T05:38:54Z: build-flow for tasks B, C and D still running.
- 2026-12-02T06:18:57.940Z: Lease heartbeat 2026-12-02T06:18:57Z: build-flow for tasks B, C and D still running.
- 2026-12-02T06:34:38.301Z: Tasks B, C and D done in build-flow wf_3140f783-785 and reviewed clean, committed as 669abdf. AC2: 380 dates (365 SP 2020-07-01 to 2021-06-30, 15 NRT 2026-11-17 to 2026-12-01) on release d6e082b, 40190 rows each side, 0 differing rows in every column, run 2026-12-02 04:34Z to 05:01Z. AC4 (amended): changed-branch median 12274.5 to 4014.5 ms on 2021-02-02 and 1186.7 to 1007.2 ms on 2026-11-17. Whole-statement medians are reported only. Docs: docs/research/2026-11-28-exposure-join-order.md, a superseded pointer in the 2026-11-23 note, walkthrough 51. build-flow verification: pytest 1140 passed, 1 skipped; ruff and mypy clean. scan-identity: 7 baseline lines, all in stories/.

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
