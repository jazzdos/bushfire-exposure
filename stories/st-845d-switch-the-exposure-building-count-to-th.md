---
id: st-845d
title: Switch the exposure building count to the dissolved-buffer form
type: feature
priority: P2
complexity: hard
depends_on: []
discovered_from: st-694b
touches: [src/fire_exposure/sql/transforms/exposure_daily.sql, tests/**, docs/walkthroughs/**, docs/research/**]
exclusive: false
created: 2026-11-23
updated: 2026-11-23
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

## Questions
