---
id: st-5337
title: Load OSM buildings into a versioned ref.building partition
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-aa35, st-4132]
touches: [src/fire_exposure/load/buildings.py, src/fire_exposure/load/osmconf.ini, src/fire_exposure/sql/migrations/15*, src/fire_exposure/cli/ref_load_osm.py, tests/test_load_buildings.py, tests/fixtures/osm/**, tests/fixtures/abs/**, docs/walkthroughs/15-buildings-load.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 5 (`ref.building` list-partitioned by `version_id`) and section 6 (Postcodes).

- Migration: `ref.building` (version_id, osm_type n/w/r, osm_id, building tag, `geom geometry(Geometry, 9473)` holding polygons and points, mb_code_2021; PK version_id, osm_type, osm_id), partitioned by LIST (version_id), with a GiST index per partition; view `ref.building_current` on the newest loaded version.
- Loader `src/fire_exposure/load/buildings.py`: `ogr2ogr --config OSM_CONFIG_FILE src/fire_exposure/load/osmconf.ini` reads the filtered PBF's `multipolygons` and `points` layers into staging. The shipped `osmconf.ini` is GDAL's default with `building` added to the `points` layer's `attributes`, because the default leaves it in `other_tags` for nodes; SQL creates the version's partition, inserts with `ST_Transform` from 4326, assigns `mb_code_2021` once by `ST_PointOnSurface` inside `ref.mesh_block` (NULL when outside every mesh block), and sets the version's row_count, all in one transaction. Loading a version that already has rows is a no-op. Old partitions are kept.
- CLI: `fire-exposure ref load-osm`.
- The S13b and S14 fixtures may be adjusted so that some fixture buildings fall inside fixture mesh blocks and one falls outside.

## Acceptance Criteria

- [ ] Loading the filtered fixture leaves 4 rows in the new partition: 3 polygons and 1 point, and the point's `building` column holds its tag value (db test).
- [ ] Buildings inside a fixture mesh block carry its `mb_code_2021`, and the NULL count equals the number of fixture buildings outside all mesh blocks (db test).
- [ ] Loading a second version leaves the first version's rows unchanged and `ref.building_current` returns the second (db test).
- [ ] Loading the same version twice leaves the partition checksum unchanged (db test).
- [ ] `Find_SRID('ref', 'building', 'geom')` returns 9473 and each partition has a GiST index (db test).
- [ ] `docs/walkthroughs/15-buildings-load.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
