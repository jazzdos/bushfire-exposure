---
id: st-e0b3
title: Reference layers (M2)
type: epic
priority: P1
depends_on: [st-4132, st-5337, st-aa35, st-c679, st-d487]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
parked_complexity: routine
---
## Description

Milestone M2: ABS ASGS 2021 mesh blocks and Postal Areas, Census 2021 dwelling and person counts per mesh block, the mesh block to Postal Area allocation, and OSM buildings from the Geofabrik Australia extract. Design sections 4 (`sources/abs.py`, `sources/osm.py`), 5 (ref tables) and 6 (Postcodes).

These stories build and test the code on small fixtures on lux. The full WA download and load runs on luminosity in S25, because the Geofabrik extract is about 1 GB. Licences to confirm and record in `data/SOURCES.md`: ABS CC BY 4.0, OSM ODbL. GDAL 3.11 on lux (`ogr2ogr`) has the PostgreSQL, GPKG and OSM drivers. CI needs `gdal-bin` and `osmium-tool` installed in the workflow; S13b and S14 add them to the S03 workflow, so both depend on S03.

Board conventions are in epic E0 and AGENTS.md.

## Implementation Plan

## Implementation Notes

- 2026-11-20T07:22:27.630Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-4132,st-5337,st-aa35,st-c679,st-d487), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.

## Questions

- 2026-11-20T05:24:49.954Z: Epic st-e0b3 (Reference layers (M2)) has no work of its own and no acceptance criteria; it is complete only when its 5 child stories are done (in-review: st-c679; todo: st-4132, st-5337, st-aa35, st-d487). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
