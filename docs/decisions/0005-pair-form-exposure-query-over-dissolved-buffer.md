# 0005 Pair-form exposure query over the dissolved-buffer form

Status: accepted, 2026-11-28.

## Context

The design (section 6, Exposure definition, last bullet) says to compare two
forms of the buildings-exposed count with `EXPLAIN ANALYZE` on a real fire day
and keep the faster by median warm time.

- The pair form, in `src/fire_exposure/sql/transforms/exposure_daily.sql`,
  finds each (radius, building, hotspot) match with `ST_DWithin` in a
  MATERIALIZED CTE `nearby`, then takes DISTINCT per radius and building. It
  was introduced by st-38b3 and replaced an EXISTS semi-join that took 229 s
  for 2021-02-02 ([walkthrough 45](../walkthroughs/45-exposure-indexed-plan.md),
  [ops log](../ops-log.md#2026-11-22-exposure-transform-probes-the-building-index)).
- The dissolved form builds one buffer per radius, unions it over the passing
  hotspots and intersects it with the buildings.

st-694b compared the two on 2021-02-02
([walkthrough 20](../walkthroughs/20-query-plans.md),
[research note](../research/2026-11-23-exposure-query-plans.md)). Dissolved
variant B took 922.023 ms against 9705.070 ms for the production counting
part. Variant B matched production at `quad_segs` 32, but at `quad_segs` 8, 8
of 22 rows differed, because `ST_Buffer` draws an inscribed polygon and
`ST_Intersects` against it misses buildings in the sliver at the circle edge
that `ST_DWithin` counts. The dissolved form also cannot produce the distinct
`hotspots` column.

The dense near-real-time date 2026-11-17 (4294 passing hotspots) reversed the
result. A prototype on 2026-11-23 gave a production median of 5562 ms, 6022 to
6687 ms for an inexact dissolved lower bound and 8823 ms for an exact dissolved
form ([walkthrough 51](../walkthroughs/51-exposure-query-join-order.md),
[research note](../research/2026-11-28-exposure-join-order.md)). The 2026-11-23
note is marked superseded for the production decision.

## Decision

Keep the pair form for `buildings_exposed` and `hotspots`. Move the
`mesh_block` join after the DISTINCT step, so it runs once per distinct
building and not once per match (st-845d). The dissolved buffer remains only
inside the ABS dwellings step (`buffer_union`). The project owner approved this
as option (a) on 2026-11-28.

## Consequences

- The counts are exact by construction. The pair form enumerates the same
  `ST_DWithin` pairs as before, so no buffer approximation enters
  `buildings_exposed` or `hotspots`.
- An equivalence diff over 380 dates (365 of the 2020-21 season and 15
  near-real-time dates) found 0 differing rows, with 40,190 rows on each side
  ([walkthrough 51](../walkthroughs/51-exposure-query-join-order.md)).
- The median of the changed branch fell from 12274.5 ms to 4014.5 ms on
  2021-02-02 and from 1186.7 ms to 1007.2 ms on 2026-11-17. AC4 was amended on
  2026-12-02 to judge the changed branch, because the unchanged `abs_exposed`
  branch spilled about 419 MB to disk and varied from run to run by more than
  the saving. Story st-970e removed that spill on 2026-12-04 by making
  `abs_share` MATERIALIZED
  ([walkthrough 54](../walkthroughs/54-abs-exposed-sort-spill.md)).
- The whole-statement median on 2026-11-17 is higher than before the change
  (6457.9 ms against 5648.7 ms). On 2021-02-02 it is lower.
- The cost of the pair form follows the number of matches, 1,347,552 on
  2021-02-02, so a date with many hotspots near many buildings costs more.
- The dissolved-form comparison figures from 2026-11-23 are as recorded on the
  board. The prototype outputs were not kept, so they cannot be reproduced from
  the repo.
- `tests/test_exposure_plan.py` pins the plan shape: the `CTE nearby` subtree
  reads no `mesh_block` and still probes the building GiST index.
