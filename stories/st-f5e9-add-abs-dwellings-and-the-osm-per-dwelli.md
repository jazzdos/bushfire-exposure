---
id: st-f5e9
title: Add ABS dwellings and the OSM-per-dwelling ratio to the mart
type: feature
epic: st-bbd0
priority: P1
depends_on: [st-8d7b]
touches: [src/fire_exposure/exposure.py, src/fire_exposure/sql/transforms/**, src/fire_exposure/sql/migrations/17*, tests/test_exposure_dwellings.py, docs/walkthroughs/17-dwellings.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 6 (ABS check). Add `abs_dwellings_exposed` and `osm_buildings_per_dwelling` to `mart.exposure_daily`.

- `abs_dwellings_exposed`: the sum over mesh blocks of dwellings times the share of the mesh block's area inside the union of that day's buffers at r (EPSG:9473). This assumes dwellings are spread evenly within a mesh block; the walkthrough says so.
- `abs_dwellings_exposed` gets `CHECK (>= 0)`. Mesh blocks with NULL geometry contribute nothing.
- `osm_buildings_per_dwelling` = buildings_exposed / abs_dwellings_exposed, NULL when the denominator is 0. It is a ratio, not completeness, because OSM buildings include sheds and commercial buildings.
- Rows are also written for Postal Areas with `buildings_exposed = 0` and `abs_dwellings_exposed > 0`, because those show where OSM coverage is missing.

## Acceptance Criteria

- [ ] A mesh block with 10 dwellings and half its area inside the buffer contributes 5.0 within 1e-6 (db test).
- [ ] Two overlapping buffers over one mesh block do not double-count its area (db test).
- [ ] The ratio is NULL when `abs_dwellings_exposed` is 0 (db test).
- [ ] A Postal Area with exposed dwellings and no OSM buildings gets a row with `buildings_exposed = 0` (db test).
- [ ] Running a date twice leaves the mart checksum unchanged (db test).
- [ ] `docs/walkthroughs/17-dwellings.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
