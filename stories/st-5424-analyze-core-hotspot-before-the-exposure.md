---
id: st-5424
title: Analyze core.hotspot before the exposure transform is planned
type: bug
priority: P2
depends_on: []
discovered_from: st-83f8
touches: [src/fire_exposure/load/hotspots.py, tests/test_exposure.py, docs/ops-log.md]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---

## Description

Found in st-83f8 (2026-11-22, backfill on luminosity). The exposure step for 2026-11-20 ran 44 min before it was cancelled and the one for 2026-11-21 took 41 min, while 2026-11-17 to 19 took 52 to 61 s. Rerun at 11:08Z with current statistics, the 2026-11-20 exposure step took 120 s. Cause: daily_assets fetches and loads a date's hotspots, then compute_exposure in src/fire_exposure/exposure.py plans src/fire_exposure/sql/transforms/exposure_daily.sql seconds later, before autovacuum has analyzed core.hotspot. With no pg_stats entry for the new utc_date the planner estimates 1 hotspot row. In the exposed CTE it then picks a Nested Loop Semi Join over every building and radius (388631 x 3 rows) against a Materialize of the date's hotspots with st_dwithin as an unindexed join filter, about 4 billion distance calls for 3589 passing hotspots on the 1 CPU postgis container. With statistics it uses an index scan on hotspot_geom_gist instead. Timing evidence: autoanalyze of core.hotspot ran at about :06 past each minute (3 autoanalyzes in the run); the 2026-11-20 exposure step started 10:19:02Z, 4 s before the analyze that first included that date; 2026-11-19 started 10:19:07Z and took 61 s; 2026-11-21 started 10:21:28Z, before the 10:22:06Z analyze. EXPLAIN for a date not yet in pg_stats (2026-11-22) shows the slow plan. Every daily_refresh tick computes exposure for a date loaded seconds earlier, so every daily run takes this path, and peak-season hotspot counts would push it to hours. Suggested fix: ANALYZE core.hotspot in its own statement after the hotspot load commits (src/fire_exposure/load/hotspots.py), not inside the compute_exposure transaction, because ANALYZE takes a ShareUpdateExclusiveLock that would serialize two concurrent exposure runs until commit. Out of scope for st-83f8, a live-load story that changes no code.

## Acceptance Criteria

- [ ] A db-marked test loads hotspots for a utc_date that has no pg_stats entry through the same load path daily_assets uses and then asserts that EXPLAIN of the exposure transform for that date scans core.hotspot through hotspot_geom_gist in the exposed CTE
- [ ] The test fails on the code before the fix and passes after it
- [ ] ANALYZE of core.hotspot runs outside the compute_exposure transaction
- [ ] docs/ops-log.md records the cause with the st-83f8 timings and states that the fix takes effect when main is next shipped with deploy/ship.sh
- [ ] docs/walkthroughs/44-hotspot-analyze.md (or the next free number) exists with the H2 sections What changed and Why and How to check and Likely questions

## Implementation Plan

## Implementation Notes

## Questions
