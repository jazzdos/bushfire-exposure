---
id: st-aa35
title: Load ABS mesh blocks and Postal Areas into the ref schema
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-18e2, st-7f84, st-d487, st-c679]
touches: [src/fire_exposure/load/abs.py, src/fire_exposure/sql/migrations/13*, src/fire_exposure/cli/ref_load_abs.py, .github/**, tests/test_load_abs.py, tests/fixtures/abs/make_shapes.py, tests/fixtures/abs/shp/**, docs/walkthroughs/13b-abs-load.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Source layouts (checked 2026-11-20 by opening the real files): shapefile fields for mesh blocks `MB_CODE21` (text, 11) and `STE_CODE21` (text, `'5'` is WA); Postal Areas `POA_CODE21` (text, 4, keeps leading zeros such as `0800`), no state field. The mesh block `.prj` carries EPSG 7844; the Postal Area `.prj` has no authority clause, but its `.shp.xml` gives WKID 7844. The workbook layouts and parsers are in S13a.

Work:

- Migration: `ref.abs_edition` (edition, source sha256s, loaded_at), `ref.mesh_block` (mb_code_2021 PK, mb_category, state_code, dwellings, persons, poa_code_2021, `geom geometry(MultiPolygon, 9473)` with GiST, nullable), `ref.postal_area` (poa_code_2021 PK, geom MultiPolygon 9473 with GiST), `ref.geometry_repair` (layer, key, reason, repaired_at).
- Loader `src/fire_exposure/load/abs.py`:
  - Check the source CRS is EPSG:7844 (read from `.prj`, falling back to the `.shp.xml` WKID) and raise `CrsMismatchError` otherwise (pattern: `~/Documents/geospatial-framework/src/geoframe/crs.py`, `expect_epsg`).
  - `ogr2ogr` the mesh block shapefile into a `stage` schema filtered to `STE_CODE21` equal to the area's `abs_state_code` from `areas.toml` (S09), never a literal in SQL.
  - Read counts and allocation with the S13a parsers.
  - Select Postal Areas as those any WA mesh block maps to, never by a `6` prefix, so `0872` is kept. Keep the 5 WA mesh blocks with null geometry in the counts with `geom` NULL (they stay out of spatial joins); skip the null-geometry Postal Areas `9494`, `9797` and `ZZZZ`. Report both counts in the walkthrough.
  - SQL transforms to 9473, repairs invalid polygons with `ST_CollectionExtract(ST_MakeValid(geom), 3)` (plain `ST_MakeValid` can return a GeometryCollection, which a MultiPolygon column rejects) and logs each repair to `ref.geometry_repair` (pattern: `~/Documents/accu-tracker/src/accu_tracker/boundaries.py`), joins dwellings, persons and `poa_code_2021`, and swaps the tables in one transaction. Reloading the same edition and sha256s is a no-op.
- CLI: `fire-exposure ref load-abs` (module `cli/ref_load_abs.py`, in the shared `ref` group).
- Fixtures: `tests/fixtures/abs/make_shapes.py` builds with `ogr2ogr` from inline WKT, using the real field names, a mesh block shapefile with the 4 WA mesh blocks of the S13a workbooks (one self-intersecting into a bow-tie) plus 1 from another state, and a Postal Area shapefile with the 2 Postal Areas (one coded `0872`) plus `9797` with null geometry. Commit the script and its output.
- Add `gdal-bin` to the S03 CI workflow setup.

## Acceptance Criteria

- [ ] Loading the fixture leaves 4 rows in `ref.mesh_block` and 2 in `ref.postal_area`; the other-state mesh block and `9797` are absent (db test).
- [ ] Postal Area `0872` is loaded with its leading zero, and `poa_code_2021` is a text column (db test).
- [ ] Each mesh block carries the dwellings, persons and `poa_code_2021` from the S13a fixture workbooks (db test).
- [ ] `Find_SRID` on both geometry columns returns 9473 and every non-null geometry passes `ST_IsValid` (db test).
- [ ] The bow-tie fixture polygon produces exactly one `ref.geometry_repair` row and is stored as a valid MultiPolygon (db test).
- [ ] A source in a CRS other than EPSG:7844 raises `CrsMismatchError` before anything is written (db test).
- [ ] Reloading the same files leaves both table checksums unchanged (db test).
- [ ] `grep -rn "'5'" src/fire_exposure/sql src/fire_exposure/load/abs.py` prints nothing.
- [ ] The CI workflow installs `gdal-bin` and `actionlint` still exits 0.
- [ ] `docs/walkthroughs/13b-abs-load.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
