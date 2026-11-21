---
id: st-aa35
title: Load ABS mesh blocks and Postal Areas into the ref schema
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-18e2, st-7f84, st-d487, st-c679]
touches: [.github/workflows/test.yml, docs/walkthroughs/13b-abs-load.md, src/fire_exposure/cli/ref_load_abs.py, src/fire_exposure/load/abs.py, src/fire_exposure/sql/migrations/1301_abs_reference.sql, tests/fixtures/abs/make_shapes.py, tests/fixtures/abs/shp/mb/MB_2021_AUST_GDA2020.dbf, tests/fixtures/abs/shp/mb/MB_2021_AUST_GDA2020.prj, tests/fixtures/abs/shp/mb/MB_2021_AUST_GDA2020.shp, tests/fixtures/abs/shp/mb/MB_2021_AUST_GDA2020.shx, tests/fixtures/abs/shp/poa/POA_2021_AUST_GDA2020.dbf, tests/fixtures/abs/shp/poa/POA_2021_AUST_GDA2020.prj, tests/fixtures/abs/shp/poa/POA_2021_AUST_GDA2020.shp, tests/fixtures/abs/shp/poa/POA_2021_AUST_GDA2020.shp.xml, tests/fixtures/abs/shp/poa/POA_2021_AUST_GDA2020.shx, tests/test_abs_migration.py, tests/test_abs_shapes.py, tests/test_ci_config.py, tests/test_cli_ref_load_abs.py, tests/test_load_abs.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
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

# st-aa35 (S13b): Load ABS mesh blocks and Postal Areas into the ref schema

All paths are relative to the story worktree `.worktrees/st-aa35`.

## Verified against the worktree (prerequisites have merged)

- S13a parsers exist: `src/fire_exposure/sources/abs_workbooks.py` has `read_mb_counts(path, state_code) -> list[MbCount]` (fields `mb_code_2021, mb_category, area_albers_sqkm, dwellings, persons`), `read_mb_poa(path) -> dict[str, str]` and `AbsLayoutError`. Fixture workbooks are `tests/fixtures/abs/abs_mb_counts_2021.xlsx` and `abs_mb_poa_2021.xlsx`, written by `tests/fixtures/abs/make_workbooks.py`. The 4 WA mesh blocks are `50000010000` (Residential, 12 dwellings, 31 persons, POA `0872`), `50000020000` (Residential, 9, 22, `6430`), `50000030000` (Commercial, 0, 0, `6430`), `50000040000` (Parkland, 3, 7, `9797`). A Victorian row `20000010000` (state `2`) is in the counts workbook only.
- S09 exists: `fire_exposure.sources.firms.load_areas()` returns `Area` objects; `Area.abs_state_code` is `"5"` for `wa` (`src/fire_exposure/areas.toml`).
- S12 exists: `fire_exposure.sources.abs.DATASETS` lists datasets `abs_mb_2021`, `abs_poa_2021`, `abs_mb_counts_2021` and `abs_mb_poa_2021`; the first two land as zips under `<data_root>/raw/<dataset>/<as_of>/<filename>`.
- S03 exists: `.github/workflows/test.yml`; `tests/test_ci_config.py::test_osmium_installed_before_pytest` asserts exactly one install step mentioning osmium-tool.
- S04 migration runner: file name must match `NNNN_slug.sql`; story 13 uses `1301_abs_reference.sql`. The `ref` schema already exists (`0001_base.sql`); the SRID 9473 row is in `spatial_ref_sys`. `tests/conftest.py` gives each `@pytest.mark.db` test a fresh DB (`db_dsn`; `fresh_database` registers 9473, PostGIS ships 7844). Test pattern: `migrate(connect(dsn))`.
- CLI pattern: `cli/ref_fetch_osm.py` (group via `group(app, "ref")`, `--dsn` with envvar `FIRE_EXPOSURE_DSN`, `--area`, exit 2 for usage errors, 1 for failures).
- Local tooling: GDAL 3.11 `ogr2ogr` with the PostgreSQL driver, `actionlint` and the PostGIS container (`fire-exposure-testdb`, port 55432) are present.
- Prototype results that shape the design:
  - `ogr2ogr -f PostgreSQL "PG:"` with only `PGHOST/PGPORT/PGUSER/PGPASSWORD/PGDATABASE` in the environment connects. No secrets go on the command line.
  - `-nlt PROMOTE_TO_MULTI` gives `geometry(MultiPolygon, ...)`; null shapefile features load as NULL geometry.
  - ogr2ogr invents SRID 900914 for a `.prj` without an authority clause, so the stage load must pass `-lco SRID=7844` (checked separately by the loader's own CRS guard).
  - The default ogr2ogr-written `.prj` has no authority clause, so the fixture script must overwrite the mesh block `.prj` with an authority-bearing WKT.
  - A bow-tie ring survives a shapefile round trip, so the invalid polygon reaches PostGIS.

## Design decisions (to state in the walkthrough)

- Tables hold one ASGS edition at a time. `ref.abs_edition` has PK `edition` plus `state_code` and the four source sha256s. A reload with the same edition, state and four digests returns "unchanged" without staging or parsing. Any change replaces the tables.
- "Swap in one transaction" is implemented as `TRUNCATE` plus `INSERT ... SELECT` of `ref.mesh_block`, `ref.postal_area` and `ref.geometry_repair`, plus the `abs_edition` upsert, all in one transaction. Same atomic outcome as a table swap, but PKs, GiST indexes and any later dependent views survive.
- `ref.geometry_repair` describes the current tables only, so it is replaced on every real reload.
- The mesh block row set is driven by the S13a counts (WA only), LEFT JOINed to staged geometry. Mesh blocks with a null shape, or absent from the shapefile, keep `geom` NULL (the real file has 5). Every WA mesh block needs an allocation row, else `AbsLoadError`. Every staged WA shapefile code must exist in the counts, else `AbsLoadError`.
- Postal Areas are exactly the POA codes the WA allocation maps to, never a prefix test. The POA shapefile is staged whole; selection is `poa_code21 = ANY(selected)` in SQL, and null-geometry rows (`9494`, `9797`, `ZZZZ`) fall out because they have no geometry. Report selected, loaded and skipped codes.
- The state code is always `Area.abs_state_code` from `areas.toml` and is passed to ogr2ogr `-where` and to SQL as a parameter. The literal `'5'` never appears in `src/fire_exposure/sql` or `load/abs.py`.
- Fixture interpretation: the 4th WA mesh block (`50000040000`, the offshore Parkland one allocated to `9797`) has a null shape. That makes the fixture exercise the null-geometry rule: 4 rows, 1 with `geom` NULL.

## Steps

1. Fixtures (`tests/fixtures/abs/make_shapes.py`, output `tests/fixtures/abs/shp/`). Builds both layers with `ogr2ogr` from inline WKT through a temporary CSV plus `.csvt`, using real field names (MB: `MB_CODE21` String(11), `MB_CAT21`, `STE_CODE21` String(1), `AREASQKM21`; POA: `POA_CODE21` String(4), `POA_NAME21`, `AREASQKM21`). Mesh block layer: 4 WA blocks (block 2 a bow-tie, block 4 null geometry) plus the Victorian `20000010000`. POA layer: `0872`, `6430` and `9797` with null geometry. The mesh block `.prj` is overwritten with WKT carrying `AUTHORITY["EPSG","7844"]`; the POA `.prj` stays authority-free and a `.shp.xml` with `<WKID>7844</WKID>` is written. Test proves: regenerating into a temp dir matches the committed files (compare `ogr2ogr -f CSV /vsistdout/ ... -lco GEOMETRY=AS_WKT` output, because `.dbf` headers carry a date).
2. Migration `src/fire_exposure/sql/migrations/1301_abs_reference.sql`: `ref.abs_edition`, `ref.mesh_block`, `ref.postal_area`, `ref.geometry_repair`, with GiST indexes. Test proves: columns, types (`poa_code_2021` is `text`), `Find_SRID` returns 9473 on both geom columns, and a MultiPolygon column rejects other types.
3. CI: `.github/workflows/test.yml` installs `gdal-bin` next to osmium-tool. `tests/test_ci_config.py` gains a gdal-bin-before-pytest assertion and the osmium test still passes. Test proves: the workflow installs it; `actionlint` exits 0.
4. Loader `src/fire_exposure/load/abs.py` (details in the batch prompt). Public surface: `CrsMismatchError`, `AbsLoadError`, `OgrError`, `read_source_epsg`, `expect_epsg`, `AbsLoadResult`, `load_abs(dsn, *, area_key, mb_shapefile, poa_shapefile, counts_workbook, allocation_workbook, edition, workdir)`. Flow: digests, CRS guard on both layers (before any write), parse workbooks, advisory lock, no-op check, `CREATE SCHEMA IF NOT EXISTS stage`, two `ogr2ogr` stage loads, one replacement transaction, stage tables dropped in `finally`.
5. CLI `src/fire_exposure/cli/ref_load_abs.py`: `fire-exposure ref load-abs [--area wa] [--edition ...] [--mb PATH] [--poa PATH] [--counts PATH] [--allocation PATH] [--dsn ...]`. Without path options it uses the newest landed file of each dataset under `Paths.from_env().raw`.
6. Tests `tests/test_load_abs.py` (details in the prompts) cover every acceptance criterion; the walkthrough `docs/walkthroughs/13b-abs-load.md` is written last.
7. Gates: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (prints nothing), `actionlint`, and `grep -rn "'5'" src/fire_exposure/sql src/fire_exposure/load/abs.py` (prints nothing). Colima and `scripts/db-up` must be running.

## What each acceptance test proves

- Fixture load: `ref.mesh_block` 4 rows (`20000010000` absent), `ref.postal_area` 2 rows (`9797` absent).
- Leading zero: `0872` present and `data_type = 'text'` for both `poa_code_2021` columns.
- Attributes: each mesh block's dwellings, persons and `poa_code_2021` equal the S13a workbook values.
- SRID and validity: `Find_SRID('ref','mesh_block','geom')` and the postal_area one equal 9473; no non-null geometry fails `ST_IsValid`; the null-geometry mesh block stays with `geom` NULL.
- Bow-tie: exactly one `ref.geometry_repair` row (layer `mesh_block`, key `50000020000`) and the stored geometry is a valid `MULTIPOLYGON`.
- CRS: a copy of the fixture whose `.prj` is EPSG:4326 (or authority-free with no or wrong `.shp.xml`) raises `CrsMismatchError`; afterwards all ref tables are empty and there is no `stage` schema.
- Reload: identical inputs return "unchanged" and leave `md5` checksums of both tables and `abs_edition.loaded_at` unchanged.
- Static: the grep is empty; the CI file lists `gdal-bin`.

## Implementation Notes

## Questions
