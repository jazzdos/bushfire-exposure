---
id: st-e0b3
title: Reference layers (M2)
type: epic
priority: P1
depends_on: []
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Milestone M2: ABS ASGS 2021 mesh blocks and Postal Areas, Census 2021 dwelling and person counts per mesh block, the mesh block to Postal Area allocation, and OSM buildings from the Geofabrik Australia extract. Design sections 4 (`sources/abs.py`, `sources/osm.py`), 5 (ref tables) and 6 (Postcodes).

These stories build and test the code on small fixtures on lux. The full WA download and load runs on luminosity in S25, because the Geofabrik extract is about 1 GB. Licences to confirm and record in `data/SOURCES.md`: ABS CC BY 4.0, OSM ODbL. GDAL 3.11 on lux (`ogr2ogr`) has the PostgreSQL, GPKG and OSM drivers. CI needs `gdal-bin` and `osmium-tool` installed in the workflow; S13b and S14 add them to the S03 workflow, so both depend on S03.

Board conventions are in epic E0 and AGENTS.md.

## Implementation Plan

## Implementation Notes

## Questions
