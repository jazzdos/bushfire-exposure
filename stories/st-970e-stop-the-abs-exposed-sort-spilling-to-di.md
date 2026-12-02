---
id: st-970e
title: Stop the abs_exposed sort spilling to disk in the exposure query
type: chore
priority: P2
complexity: hard
depends_on: [st-845d]
discovered_from: st-845d
touches: [src/fire_exposure/sql/transforms/exposure_daily.sql]
exclusive: false
created: 2026-11-28
updated: 2026-11-28
---

## Description

On luminosity on 2026-11-17 (4294 passing hotspots) the abs_exposed branch of src/fire_exposure/sql/transforms/exposure_daily.sql takes 4.1 to 5.8 s per warm run, 70 to 85 percent of the statement's Execution Time. In every plan it is an Incremental Sort with 2 pre-sorted groups that spills to disk (external merge, peak about 419 MB) under a GroupAggregate that runs st_covers per mesh block against a dissolved buffer, about 2,531 mesh blocks per radius. Its run-to-run range (1.7 s) is larger than the whole saving from st-845d, which made st-845d's whole-statement timing criterion fail on that date. st-845d changes only the building-count side (nearby, exposed, hit) and leaves buffer_union and abs_exposed untouched, so this is out of scope there. Depends on st-845d because both edit the same transform file; Jarrod may drop the dependency if st-845d is closed as won't do. Measurements: st-845d timing runs of 2026-11-28 on release d6e082b, building version 1, default profile.

## Acceptance Criteria

- [ ] Three warm EXPLAIN (ANALYZE BUFFERS) runs on luminosity for 2026-11-17 show no disk spill in the abs_exposed branch
- [ ] The median whole-statement Execution Time of those runs on 2026-11-17 and 2021-02-02 is lower than the release in production at measurement time
- [ ] A read-only diff on luminosity shows abs_dwellings_exposed and osm_buildings_per_dwelling identical to production on every date from 2020-07-01 to 2021-06-30 and every NRT date in mart.exposure_current
- [ ] uv run pytest -q passes and the story walkthrough exists with the four H2 sections

## Implementation Plan

## Implementation Notes

## Questions
