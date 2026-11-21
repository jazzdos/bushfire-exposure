# S13b: ABS mesh blocks and Postal Areas loader

## What changed

- `src/fire_exposure/sql/migrations/1301_abs_reference.sql` (new) creates four tables in the `ref` schema: `ref.abs_edition`, `ref.mesh_block`, `ref.postal_area` and `ref.geometry_repair`. Both geometry columns are `MultiPolygon` in EPSG:9473 with a GiST index. `ref.mesh_block.geom` is nullable, `ref.postal_area.geom` is not.
- `src/fire_exposure/load/abs.py` (new) holds `load_abs(...)`, which returns an `AbsLoadResult` and raises `AbsLoadError`, `CrsMismatchError` or `OgrError`.
  - Inputs are the Mesh Block and Postal Area shapefiles (each a `.shp` or a `.zip`) and the two workbooks read by S13a.
  - It checks the CRS, stages the shapefiles with `ogr2ogr`, then replaces the reference tables in one transaction.
  - Re-running with the same edition, state and file digests changes nothing.
- `src/fire_exposure/cli/ref_load_abs.py` (new) adds `fire-exposure ref load-abs`. Options are `--area` (default `wa`), `--edition`, `--mb`, `--poa`, `--counts`, `--allocation` and `--dsn` (also read from `FIRE_EXPOSURE_DSN`).
  - Without a path option the command uses the file in the newest as_of directory under `raw/<dataset>`. If a file is missing it exits 1 and names the dataset and `ref fetch-abs`.
  - A missing DSN or an unknown area exits 2. Load refusals exit 1 with the message on stderr.
  - On success it prints four lines: action, edition and state; mesh block count; postal areas loaded, selected and skipped; geometry repairs.
- `tests/fixtures/abs/make_shapes.py` (new) generates the synthetic shapefiles, committed under `tests/fixtures/abs/shp/`. No real ABS data is embedded.
- `.github/workflows/test.yml` installs `gdal-bin` so CI has `ogr2ogr`. `tests/test_ci_config.py` checks that.
- Tests: `tests/test_abs_migration.py`, `tests/test_abs_shapes.py`, `tests/test_load_abs.py` and `tests/test_cli_ref_load_abs.py`.

Counts. This story has not run the loader on the real ABS files; S25 does that. The real-file figures below come from the story's source check on 2026-11-20, not from a run of this code.

- Real files, per that check: the 5 WA mesh blocks with a null geometry are kept with `geom` NULL, and the null-geometry Postal Areas `9494`, `9797` and `ZZZZ` are skipped.
- Fixture, from the tests and the command below: 4 mesh blocks, 1 without geometry (`50000040000`); 3 Postal Areas selected, 2 loaded, `9797` skipped; 1 geometry repair.

## Why

- The CRS guard reads the `.prj` and then the `.shp.xml` and requires an authoritative EPSG:7844. It never infers a CRS from coordinates, and it runs before any database access. A file with no declared CRS is refused as well as a file with another one.
- `ogr2ogr` loads each shapefile into a `stage` schema. The mesh block layer is filtered by the area's `abs_state_code` from `areas.toml` while it is staged, so other states never reach the database. The stage tables are dropped afterwards, success or failure.
- Postal Areas are selected from the allocation workbook: the exact codes given to the state's mesh blocks. A `6` prefix would drop `0872`, which is a cross-border code that 14 WA mesh blocks use, and would keep codes that no WA block uses.
- Geometry is repaired with `ST_CollectionExtract(ST_MakeValid(geom), 3)`. Plain `ST_MakeValid` can return a GeometryCollection, for example a polygon plus a stray line, and a `MultiPolygon` column rejects that. Extracting type 3 keeps only the polygon parts. Each repaired row is logged in `ref.geometry_repair` with a reason. A geometry that is still invalid or empty after repair fails the load.
- One transaction does `TRUNCATE` plus `INSERT`. The alternative was loading into new tables and renaming them. Renaming leaves the old primary keys and GiST indexes under their old names and needs the indexes rebuilt. `TRUNCATE` keeps them, and if anything fails the transaction rolls back and the previous data stays.
- One edition is held at a time. `ref.abs_edition` keeps one row per edition with the state and the sha256 of each of the four files. A reload with the same edition, state and digests is a no-op. The same edition name with different digests, or a different edition name, replaces the data.
- The repair log is replaced on every load, so it describes the data now in the tables and not a mix of loads.
- The database password goes to `ogr2ogr` through `PG*` environment variables, not the command line, so it never shows in a process list. The DSN is never printed.
- A mesh block with no shape keeps its row with `geom` NULL, because its dwellings still belong in ABS totals. A Postal Area without a shape cannot be stored, so it is skipped and reported.

## How to check

Start the test database:

```
scripts/db-up
```

Run the story tests:

```
uv run pytest tests/test_load_abs.py tests/test_cli_ref_load_abs.py -q
```

Expected output: `38 passed`.

Regenerate the shapefile fixtures into a temporary directory, not over the committed files:

```
uv run python tests/fixtures/abs/make_shapes.py "$(mktemp -d)"
```

Expected output: two lines, `wrote <dir>/mb/MB_2021_AUST_GDA2020.shp` and `wrote <dir>/poa/POA_2021_AUST_GDA2020.shp`.

Run the command against the fixtures in a scratch database:

```
docker exec fire-exposure-testdb psql -U postgres -h 127.0.0.1 -c 'CREATE DATABASE scratch'
DSN=postgresql://postgres@127.0.0.1:55432/scratch
uv run fire-exposure migrate --dsn "$DSN"
uv run fire-exposure ref load-abs --dsn "$DSN" \
  --mb tests/fixtures/abs/shp/mb/MB_2021_AUST_GDA2020.shp \
  --poa tests/fixtures/abs/shp/poa/POA_2021_AUST_GDA2020.shp \
  --counts tests/fixtures/abs/abs_mb_counts_2021.xlsx \
  --allocation tests/fixtures/abs/abs_mb_poa_2021.xlsx
```

Expected output of the last command:

```
loaded edition ASGS Edition 3 state 5
mesh blocks: 4 (1 without geometry)
postal areas: loaded 2 of 3 selected; skipped: 9797
geometry repairs: 1
```

Run it again. The first line becomes `unchanged edition ASGS Edition 3 state 5` and the other three stay the same. Then drop the scratch database:

```
docker exec fire-exposure-testdb psql -U postgres -h 127.0.0.1 -c 'DROP DATABASE scratch'
```

Check that the state code literal is absent from the SQL and the loader:

```
grep -rn "'5'" src/fire_exposure/sql src/fire_exposure/load/abs.py
```

Expected output: nothing.

Check the workflow file:

```
actionlint
```

Expected output: nothing, exit 0.

## Likely questions

- Why `-lco SRID=7844` on the stage tables? The CRS has already been checked against 7844. Fixing the SRID makes the staged column carry that code, so `ST_Transform` to 9473 does not depend on how `ogr2ogr` would match the `.prj` text to a `spatial_ref_sys` row.
- Why is the POA layer staged whole? The set of Postal Areas to keep is known only from the allocation, and the shapefile has no state column. Staging all of them and selecting by the exact codes in SQL avoids a prefix rule. The cost is a larger stage table that is dropped at the end.
- What does a null-geometry mesh block mean downstream? `geom IS NULL` keeps it out of spatial joins, so it is never counted as exposed. Its dwellings and persons still count in ABS totals by Postal Area, so a total and an exposed count can differ by those blocks.
- Why does `poa_code_2021` have no foreign key? Mesh blocks can be allocated to non-spatial codes such as `9797`, which have no row in `ref.postal_area`. A key would reject them, and the counts would be lost.
- What happens with a different CRS? `load_abs` raises `CrsMismatchError` naming the file and the EPSG code found, or saying none was found. The command prints it and exits 1. Nothing is written.
- How do I reload a new edition? Land the new files with `ref fetch-abs` or pass the paths, then run `ref load-abs --edition "<name>"`. The tables are replaced in one transaction and `ref.abs_edition` gains a row for the new edition. If the load fails, the old data stays.
- What if the real files differ from the fixture? The counts in this note for the real files come from the 2026-11-20 source check. S25 runs the real load and will show the actual output.
