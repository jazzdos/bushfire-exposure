---
id: st-5337
title: Load OSM buildings into a versioned ref.building partition
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-aa35, st-4132]
touches: [docs/walkthroughs/15-buildings-load.md, src/fire_exposure/cli/ref_load_osm.py, src/fire_exposure/load/buildings.py, src/fire_exposure/load/osmconf.ini, src/fire_exposure/sql/migrations/1501_building.sql, tests/test_cli_ref_load_osm.py, tests/test_load_buildings.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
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

## Verification against the worktree (st-5337, HEAD 4cc426f)

Prerequisites are merged and the story's pointers hold:
- `ref.building_version` exists (`src/fire_exposure/sql/migrations/1401_building_version.sql`, S14). Its `row_count` is NULL until this story fills it. `sources/osm.py` has `clip_and_filter`, `insert_building_version`, `fetch_osm`. The filtered PBF lands at `<data_root>/raw/osm_buildings/<YYYYMMDDTHHMMSSZ>/<stem>.<area>-buildings.osm.pbf`.
- `ref.mesh_block` (1301, S13b) has `mb_code_2021 text PK`, `geom geometry(MultiPolygon, 9473)` (nullable) with a GiST index.
- `load/abs.py` provides the pattern to copy: `ogr_environment(dsn)` maps a DSN to PG* env vars, plus a `stage` schema, advisory lock, `OgrError`, ogr2ogr discovery via `shutil.which`.
- CLI modules live in `src/fire_exposure/cli/<cmd>.py` with `register(app)` and `group(app, "ref")`. Models: `cli/ref_load_abs.py` and `cli/ref_fetch_osm.py`.
- Migration numbering: story 15 uses `1501_<slug>.sql`. No `15*` file exists.
- Tools on this host: `ogr2ogr` (GDAL 3.11.4), `osmium`, and the db at 127.0.0.1:55432 (`scripts/db-up`). `psql` is not installed; use python/psycopg for ad hoc queries.

I ran the pipeline by hand. Fixture -> `osmium extract --bbox (wa) --strategy=smart` -> `tags-filter 'nwr/building!=no'` -> `ogr2ogr -f PostgreSQL PG: file.pbf <layer> -nln ... -lco SCHEMA=stage -lco GEOMETRY_NAME=geom -lco SPATIAL_INDEX=NONE --config OSM_CONFIG_FILE <ini>` gave:
- `multipolygons` layer: 3 rows. The relation r201 has `osm_id='201'`, `osm_way_id` NULL, `building='house'`. The ways w101 and w102 have `osm_id` NULL, `osm_way_id` 101/102, `building='yes'`. The untagged member way w103 is NOT emitted. SRID 4326, MULTIPOLYGON.
- `points` layer: 1 row, n301, SRID 4326. `building='yes'` only appears with the modified ini (a `building` column exists); with GDAL's default ini it would sit in `other_tags`.
- Staging columns are varchar (`osm_id`, `osm_way_id`, `building`), plus `ogc_fid` and `geom`.
- osm_type mapping: points -> 'n'; multipolygons -> 'r' when `osm_id` is not null, else 'w' using `osm_way_id`.

Fixture finding: the OSM fixture buildings are at lon 115.80-115.86, lat -31.90 to -31.96 (Perth). The committed ABS fixture mesh blocks are at 129.0/-25.9 and 121.4/-30.7, so none can contain an OSM fixture building. The story allows adjusting the S13b/S14 fixtures, but the ABS fixture counts are hard-coded across test_abs_*, test_load_abs and test_cli_ref_load_abs. Decision: leave both fixture sets unchanged. The new db tests insert their own small WA mesh blocks into `ref.mesh_block` by SQL (WKT in 4326, `ST_Multi(ST_Transform(..., 9473))`) around the Perth buildings, with one building (n301) outside all of them. This still meets the AC (buildings inside mesh blocks carry the code, NULL count = number outside).

## Design decisions

- Migration `src/fire_exposure/sql/migrations/1501_building.sql`:
  - `ref.building (version_id integer NOT NULL REFERENCES ref.building_version(version_id), osm_type char(1) NOT NULL CHECK (osm_type IN ('n','w','r')), osm_id bigint NOT NULL, building text NOT NULL, geom geometry(Geometry, 9473) NOT NULL, mb_code_2021 text, PRIMARY KEY (version_id, osm_type, osm_id)) PARTITION BY LIST (version_id)`.
  - No index on the parent. The loader creates each partition's GiST index after the bulk insert.
  - `ref.building_current` view: all columns of `ref.building` where `version_id` = the newest loaded version, i.e. `SELECT version_id FROM ref.building_version WHERE row_count IS NOT NULL ORDER BY extract_date DESC, version_id DESC LIMIT 1`.
  - Add a comment block in the file's style (see 1401). An applied migration is never edited.
- `src/fire_exposure/load/osmconf.ini`: a copy of GDAL's default `osmconf.ini` (from `/opt/local/share/gdal/osmconf.ini`, GDAL 3.11.4) with ONLY the `[points]` `attributes=` line changed to append `,building`. Put a header comment saying this and quoting the one-line difference. Verify the packaged file is included by hatch (non-py files inside `packages = ["src/fire_exposure"]` are included; `areas.toml` already ships this way).
- `src/fire_exposure/load/buildings.py`:
  - `load_buildings(dsn, *, pbf: Path, ogr2ogr: str | None = None) -> BuildingLoadResult`.
  - Frozen dataclass `BuildingLoadResult(action: Literal["loaded","unchanged"], version_id, row_count, polygons, points, without_mesh_block)`.
  - `BuildingLoadError(Exception)`; reuse `OgrError` and `ogr_environment` from `fire_exposure.load.abs` (same package, not a sibling repo).
  - Version resolution: sha256 of the pbf file (reuse `workbook_sha256` from load.abs, or a local streamed hash) must equal exactly one `ref.building_version.filtered_sha256`; otherwise raise `BuildingLoadError` ("not registered; run ref fetch-osm"). If several versions share the filtered digest, take the newest `version_id`.
  - Advisory lock with its own key pair, e.g. `(0x46455850, 0x424C4400)`, held for the whole run and released in `finally`.
  - Idempotence: if the version's `row_count IS NOT NULL`, return `unchanged` with counts read from the partition. No staging, no ogr2ogr.
  - Otherwise: `CREATE SCHEMA IF NOT EXISTS stage`; run `ogr2ogr -f PostgreSQL PG: <pbf> <layer> -overwrite -nln osm_building_mp / osm_building_pt -lco SCHEMA=stage -lco GEOMETRY_NAME=geom -lco SPATIAL_INDEX=NONE --config OSM_CONFIG_FILE <osmconf.ini path via Path(__file__).with_name("osmconf.ini")>` for layers `multipolygons` and `points`. Pass connection details via `ogr_environment(dsn)` env, never on the command line. Check ogr2ogr is present via `shutil.which`, else `OgrError` with the install hint. Staging tables are dropped in `finally`.
  - One `with conn.transaction():` (the connection is autocommit, as in load.abs) that:
    - runs `CREATE TABLE ref.building_v<id> PARTITION OF ref.building FOR VALUES IN (<id>)` built with `psycopg.sql` (`sql.Identifier`, `sql.Literal`; DDL cannot take parameters);
    - runs one `INSERT INTO ref.building_v<id> (version_id, osm_type, osm_id, building, geom, mb_code_2021)` that selects from a UNION ALL of the two staging tables. It must filter `building IS NOT NULL AND building <> 'no'` (tags-filter keeps untagged or differently tagged vertices and member ways, e.g. a tagged entrance node, and the points layer would emit them). It maps osm_type/osm_id as above, uses `ST_Transform(geom, 9473)`, and assigns the mesh block via a LEFT JOIN LATERAL on `ST_Intersects(mb.geom, ST_PointOnSurface(<geom>))` with `ORDER BY mb.mb_code_2021 LIMIT 1`. Compute the point once per row (subquery). Use ST_Multi for polygons if needed so the stored type is stable. Never use an UPDATE pass (avoids bloat);
    - runs `CREATE INDEX building_v<id>_geom_idx ON ref.building_v<id> USING gist (geom)` after the insert;
    - runs `UPDATE ref.building_version SET row_count = (SELECT count(*) FROM ref.building_v<id>) WHERE version_id = <id>`.
  - Any failure rolls back everything, so no partition or row_count is left behind. Old partitions are never dropped.
  - Summarise: polygons = rows where `ST_GeometryType` is not `ST_Point`; points = `ST_Point`; `without_mesh_block` = `mb_code_2021 IS NULL`.
  - No geometry repair pass (not in the spec); mention in the walkthrough that invalid footprints are loaded as GDAL builds them.
- `src/fire_exposure/cli/ref_load_osm.py`: `fire-exposure ref load-osm [--pbf PATH] [--dsn]`. Default pbf = the `*-buildings.osm.pbf` in the newest `as_of` directory under `<data_root>/raw/osm_buildings` (via `Paths.from_env().raw`); a missing one exits 1 with a message that points at `ref fetch-osm`. Missing DSN exits 2 with the same wording as `ref load-abs`. `BuildingLoadError`, `OgrError` and `psycopg.Error` print the message to stderr and exit 1. Output lines: `loaded building version <id>` or `unchanged building version <id>`, then `buildings: <n> (<p> polygons, <q> points)`, then `without mesh block: <k>`.
- Walkthrough `docs/walkthroughs/15-buildings-load.md` with H2 sections What changed, Why, How to check, Likely questions (in that order), following `docs/walkthroughs/README.md` and `14-osm-fetch.md`.

## Steps and what each test proves

1. Migration 1501 plus `tests/test_load_buildings.py` migration tests (db): `Find_SRID('ref','building','geom') = 9473`; `ref.building_current` exists and returns zero rows before any load; parent is partitioned by LIST (`pg_partitioned_table.partstrat = 'l'`).
2. `osmconf.ini` plus a non-db test: the `[points]` attributes include `building`, and nothing else differs from GDAL's default `[points]` section structure (assert the ini parses and the `[multipolygons]` attributes still include `building`).
3. Loader `tests/test_load_buildings.py` (db, uses `make_pbf` from `tests/osm_helpers.py` then `clip_and_filter` with `load_areas()["wa"].bbox`, then `insert_building_version`):
   - AC1: 4 rows in the new partition, 3 non-point and 1 point; the point (`n`, 301) has `building = 'yes'`; the set of (osm_type, osm_id) is exactly {r201, w101, w102, n301} (so w103, w104-w107 and tagged vertices are absent).
   - AC2: with test-local mesh blocks (one covering w101 and w102, one covering r201; n301 outside both), the first rows carry the right `mb_code_2021` and `count(*) FILTER (WHERE mb_code_2021 IS NULL) = 1`, which is n301.
   - AC3: load a second, distinct version (a second PBF produced with `osmium cat ... --output-header=osmosis_replication_timestamp=<later>` so its sha differs, registered with a later `extract_date`). Version 1's rows and checksum are unchanged, `ref.building_current` returns only version 2's rows, and both partitions exist.
   - AC4: loading the same version twice returns `unchanged` the second time and the partition md5 checksum (md5 of string_agg of ordered rows, geometry as EWKB hex) is identical. `row_count` is 4 after the first load.
   - AC5: each partition has a GiST index (join pg_inherits, pg_index, pg_class, pg_am where amname='gist').
   - Failure paths: an unregistered pbf raises `BuildingLoadError` and creates no partition; a missing ogr2ogr (`ogr2ogr="no-such-ogr2ogr"`) raises `OgrError` and leaves `row_count` NULL with no partition; staging tables are gone after success.
4. CLI `tests/test_cli_ref_load_osm.py` (db): the command with `--pbf` prints the loaded lines then the unchanged line on rerun; the default pbf discovery under a tmp `FIRE_EXPOSURE_DATA_ROOT`; missing DSN exits 2; no landed file exits 1; unregistered pbf exits 1. Also `tests/test_cli_discovery.py` must still pass (it may assert the command list; update if it enumerates commands).
5. Walkthrough 15 with the four headings (a test is not needed; a simple assert-free check is acceptable, but `scripts/scan-identity` must print nothing).
6. Gates: `uv run pytest -q` (colima and `scripts/db-up` must be up), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`.

## Implementation Notes

## Questions
