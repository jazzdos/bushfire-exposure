# 15 Buildings load

## What changed

- `src/fire_exposure/sql/migrations/1501_building.sql` (new) creates `ref.building`, list-partitioned by `version_id`. Columns are `version_id` (references `ref.building_version`), `osm_type` (`n`, `w` or `r`), `osm_id`, `building` (the tag value), `geom geometry(Geometry, 9473)` and `mb_code_2021` (nullable). The primary key is `(version_id, osm_type, osm_id)`. The parent has no index. The migration also creates the view `ref.building_current`, which returns the rows of the newest version whose `row_count` is set, ordered by `extract_date` and then `version_id`.
- `src/fire_exposure/load/buildings.py` (new) holds `load_buildings(dsn, *, pbf, ogr2ogr=None)`, which returns a frozen `BuildingLoadResult` (`action`, `version_id`, `row_count`, `polygons`, `points`, `without_mesh_block`).
  - The file's sha256 must equal the `filtered_sha256` of a `ref.building_version` row, which is what `ref fetch-osm` writes. A file that is not registered raises `BuildingLoadError`.
  - If that version already has a `row_count`, the call returns `unchanged` with counts read from the partition and does nothing else: no staging and no ogr2ogr.
  - Otherwise `ogr2ogr` stages the `multipolygons` and `points` layers into `stage.osm_building_mp` and `stage.osm_building_pt`, using the shipped `osmconf.ini`. Connection details go to ogr2ogr in `PG*` variables, not on the command line. The stage tables are dropped afterwards, whether the load succeeded or not.
  - One transaction then creates the partition `ref.building_v<version_id>`, inserts the rows, creates the partition's GiST index on `geom`, and sets `row_count` on the version row. A failure anywhere in it rolls all four steps back.
  - The insert keeps rows with `building IS NOT NULL AND building <> 'no'`, converts geometry from 4326 to 9473 with `ST_Transform`, and sets `mb_code_2021` in the same statement. The mesh block is the one that contains `ST_PointOnSurface` of the building, the lowest code if several touch it, and NULL if none does.
  - A session advisory lock serialises loads. Old partitions are never dropped.
- `src/fire_exposure/load/osmconf.ini` (new) is GDAL's default `osmconf.ini` (3.11.4) with `building` added to the `[points]` attributes.
- `src/fire_exposure/cli/ref_load_osm.py` (new) adds `fire-exposure ref load-osm [--pbf] [--version-id] [--extract-date] [--dsn]`. Without `--pbf` it takes the last `*-buildings.osm.pbf` in the newest directory under `raw/osm_buildings/`. It prints three lines: `loaded building version <id>` (or `unchanged building version <id>`), `buildings: <n> (<p> polygons, <q> points)` and `without mesh block: <m>`. A missing DSN exits 2. A missing file, no landed file, an unregistered file, an ogr2ogr failure or a database error prints the message and exits 1.
- `tests/test_load_buildings.py` and `tests/test_cli_ref_load_osm.py` (new) run against the PBF fixture from story 14. They cover:
  - the four fixture buildings (`w101`, `w102`, `r201`, `n301`) in a partition;
  - mesh block assignment;
  - a second version leaving the first untouched and becoming current;
  - a reload being a no-op;
  - the partitioning and the per-partition GiST indexes;
  - rollback after a failed ogr2ogr and after a failure inside the transaction;
  - the non-building filter and the lowest-code tie-break;
  - the `osmconf.ini` change;
  - the command's output, default file choice and exit codes.

## Why

- `building` is added to the points attributes because GDAL's default leaves it in `other_tags` for nodes. The fixture node `n301` is a building mapped as a point, and the loader needs the tag as a column on the points layer. Multipolygons already report `building`.
- `osm_type` comes from which column is set. Points are `n` with `osm_id`. Multipolygon rows are `r` with `osm_id` for a relation and `w` with `osm_way_id` for a closed way, because GDAL sets one of the two and leaves the other NULL.
- The `building IS NOT NULL AND building <> 'no'` filter is in the insert because `osmium tags-filter` keeps the objects that buildings reference, such as member ways and vertices, and those have no `building` tag of their own.
- The table is list-partitioned by version so a new extract is a new partition. The old partition stays, so earlier versions stay queryable and the exposure history can still be recomputed from the buildings it was computed on. The alternative, replacing the rows of one table, would lose that.
- The mesh block is assigned once, in the insert, so no later step needs a second spatial join between buildings and mesh blocks.
- The GiST index is created after the bulk insert, inside the same transaction, because building the index once over loaded rows is faster than maintaining it per row.
- The tests insert their own mesh blocks next to the Perth fixture buildings and do not edit the ABS fixtures, because many tests assert the counts in those fixtures.
- There is no geometry repair pass. Footprints load as GDAL builds them.
- The real WA load is not run in this story. It runs on luminosity later.

## How to check

The db tests need the test server, so run `scripts/db-up` first.

```
scripts/db-up
uv run pytest -q tests/test_load_buildings.py tests/test_cli_ref_load_osm.py
```

Expected output:

```
...................                                                      [100%]
19 passed in 39.70s
```

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected output:

```
All checks passed!
132 files already formatted
Success: no issues found in 24 source files
```

```
scripts/scan-identity; echo rc=$?
```

Expected: no findings listed, then `rc=0`.

## Likely questions

- Why partition by version and not keep one table? A new extract becomes a new partition and the old one stays, so history is kept and exposure for an earlier date can be recomputed on the buildings of that date. Dropping a version later is a `DROP TABLE` on one partition.
- Why `ST_PointOnSurface` and not the centroid? The centroid of a concave or L-shaped footprint can fall outside the polygon, in a neighbouring mesh block. `ST_PointOnSurface` is always inside the footprint (or on a point's own location), so the assigned mesh block is one the building overlaps.
- Why can `mb_code_2021` be NULL? The representative point can sit outside every loaded mesh block, for example when the mesh block table has a gap there or has not been loaded. The loader does not guess a nearest block. The command reports the count on its last line. In the tests that load the fixture without adding mesh blocks, `ref.mesh_block` is empty, so all four buildings are NULL and the command prints `without mesh block: 4`.
- Why is reloading a no-op and how do I get a new version? A file whose version already has a `row_count` returns `unchanged` and writes nothing. A new version needs a new row in `ref.building_version`, which `ref fetch-osm` inserts when the source or filtered digest differs from every earlier row. There is no flag to reload an existing version.
- Why a GiST index on each partition and not on the parent? The loader creates the index after the insert, once per partition, so it is built in one pass over loaded rows. The migration leaves the parent unindexed for that reason.
- What happens to `ref.building_current` when a load fails? Nothing changes. The partition, the rows, the index and `row_count` are in one transaction, so a failure leaves no partition and `row_count` stays NULL. The view only reads versions with a `row_count`, so it keeps showing the previous version. A rerun of the same file loads it again.
