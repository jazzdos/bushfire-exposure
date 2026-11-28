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
updated: 2026-11-28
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

## Implementation Notes

- 2026-11-23T14:11:43.032Z: The CLI split the --ac values at commas, so the checkbox list above is fragmented. The five acceptance criteria as filed are: (1) exposure_daily.sql counts buildings_exposed through a dissolved, subdivided per-radius buffer and returns the same columns as before. (2) A read-only diff on luminosity of the new SQL against the current production SQL shows zero differing rows in every output column for every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current, with the diff query and counts recorded in docs/research/. (3) The buildings_exposed construction is exact against ST_DWithin by design (for example an enlarged buffer prefilter plus an ST_DWithin recheck), and a unit test places a building just inside the radius between the inscribed polygon edge and the true circle and asserts it is counted. (4) EXPLAIN (ANALYZE, BUFFERS) of the full new SELECT, three warm runs, has a lower median than the current production SELECT on 2021-02-02 and on 2026-11-17, recorded in docs/research/. (5) uv run pytest -q passes and docs/walkthroughs/<NN>-dissolved-exposure-query.md exists with the H2 sections What changed, Why, How to check and Likely questions. Evidence: docs/research/2026-11-23-exposure-query-plans.md (st-694b).
- 2026-11-28T05:06:30.808Z: 2026-11-28 Jarrod approved option (a). These acceptance criteria supersede the five restated in the 2026-11-23 note; the checkbox list above is kept only because the CLI cannot rewrite it. (1) exposure_daily.sql keeps the production ST_DWithin pair form for buildings_exposed and hotspots, moves the mesh_block join after the DISTINCT over building matches, and returns the same columns as before. (2) Unchanged: a read-only diff on luminosity of the new SQL against the current production SQL shows zero differing rows in every output column for every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current, with the diff query and counts recorded in docs/research/. (3) The construction stays exact against ST_DWithin because it uses the same pairs as production; a unit test places a building just inside the radius, between the inscribed buffer polygon edge and the true circle, and asserts it is counted; and the research note records the dissolved-buffer form as rejected for dense dates with the timings in the 2026-11-23 park question. (4) Unchanged: EXPLAIN (ANALYZE, BUFFERS) of the full new SELECT, three warm runs, has a lower median than the current production SELECT on 2021-02-02 and on 2026-11-17, recorded in docs/research/. (5) Unchanged except the slug: uv run pytest -q passes and docs/walkthroughs/<NN>-exposure-query-join-order.md exists with the H2 sections What changed, Why, How to check and Likely questions. The change reaches luminosity only through a later deploy/ship.sh run, which is not part of this story.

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
