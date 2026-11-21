# 16 Exposure mart

## What changed

- `src/fire_exposure/sql/migrations/1601_exposure_mart.sql` (new) creates three tables and a view.
  - `ref.static_heat_source`: `cell_id` (text, primary key, not empty), `geom geometry(Polygon, 9473)` (not null, GiST index), `reason` and `built_at`. It is empty until S28 fills it.
  - `mart.exposure_computed`: one row per `(utc_date, filter_profile, building_version_id)` that has been computed, including computes that wrote no rows. The primary key is those three columns and `building_version_id` references `ref.building_version`. `filter_profile` must not be empty.
  - `mart.exposure_daily`: `utc_date`, `poa_code_2021`, `radius_m`, `building_version_id`, `filter_profile`, `buildings_exposed` and `hotspots`. The primary key is `(utc_date, filter_profile, building_version_id, poa_code_2021, radius_m)`. CHECKs: `poa_code_2021 <> ''`, `radius_m > 0`, `buildings_exposed >= 0`, `hotspots >= 0`. The foreign key `exposure_daily_computed_fkey` on `(utc_date, filter_profile, building_version_id)` points at `mart.exposure_computed`, so a daily row cannot exist without its marker. The table has no timestamp and no run id.
  - `mart.exposure_current` (view): for each date, the rows of profile `default` under the newest building version that has a marker in `mart.exposure_computed` for that date. "Newest" orders by `extract_date`, then `version_id`, as `ref.building_current` does. It picks the version from the marker table, not from the daily rows.
- `src/fire_exposure/profiles.toml` (new) holds `radii_m = [1000, 5000, 10000]` and one profile, `[profiles.default]`: VIIRS confidence `n` and `h`, MODIS minimum confidence 30 percent, SP types 1 and 3 excluded, and `apply_static_mask = true`. Other top-level tables are allowed, because S28 adds its mask thresholds here.
- `src/fire_exposure/exposure.py` (new) holds `load_config`, `compute_exposure` and `current_building_version`.
  - `load_config(path=PROFILES_PATH)` returns a frozen `ExposureConfig` (`radii_m`, and `profiles` as a read-only mapping of frozen `FilterProfile`). It raises `ExposureConfigError` for: radii that are empty, not integers, zero or negative, duplicated or not strictly ascending; a missing `default` profile; a profile with a missing or unknown key; VIIRS classes that are empty, repeated or outside `l`, `n`, `h` (stored lower case); a MODIS threshold that is not a number from 0 to 100; SP types that are repeated or outside 0 to 3 (an empty list is allowed); and a mask flag that is not a boolean. The message names the profile and the key.
  - `compute_exposure(conn, run, utc_date, *, profile="default", building_version_id=None, config=None)` returns a frozen `ExposureResult` (`utc_date`, `filter_profile`, `building_version_id`, `rows_written`, `unassigned_buildings_exposed`). The connection must be an autocommit one from `connect()` and must not be in a transaction. A `datetime` for the date raises `TypeError`, and an unknown profile raises `ExposureError`.
  - Everything runs in one transaction. It first takes `pg_advisory_xact_lock` on `date_lock_key(utc_date)`, the same key the hotspot loader takes for a date, so a load and a compute for one date never interleave.
  - The version defaults to the newest loaded one. A version passed explicitly must have a `row_count`. With none loaded the call raises `ExposureError`.
  - It runs the transform, then deletes the rows of `(utc_date, profile, version)` from `mart.exposure_daily`, inserts the `mart.exposure_computed` marker (`ON CONFLICT DO NOTHING`) and inserts the new rows. Other profiles, other versions and other dates are not touched.
  - Rows whose Postal Area is NULL are not written. Their counts per radius go to `meta.run.counts` under `unassigned_buildings_exposed`, keyed by the radius as a string, with 0 for a radius that had none. `runlog.merge_counts` writes them inside the same transaction.
  - `run.counts` is updated only after the transaction commits. If anything fails, the mart, the marker, the stored counts and `run.counts` are all unchanged.
- `src/fire_exposure/sql/transforms/exposure_daily.sql` (new) is the query, with named placeholders.
  - `passing` selects the hotspots of the UTC date that pass the profile. VIIRS passes when its confidence class is in the profile's list. MODIS passes when `confidence_pct` is at or above the threshold. A hotspot with `type` NULL or a type not in the excluded list passes. With the mask on, a hotspot that intersects any `ref.static_heat_source` cell is dropped, whether it is NRT or SP.
  - `version_building` is the version's buildings, left-joined to `ref.mesh_block` on `mb_code_2021` to get `poa_code_2021`.
  - `exposed` counts buildings per radius and Postal Area where an `EXISTS` finds a passing hotspot within `ST_DWithin(building, hotspot, radius)`. Distances are in EPSG:9473 metres and use the building's whole footprint, so a polygon counts when any edge is within the radius.
  - `hit` counts `DISTINCT hotspot_id` per radius and Postal Area over the same distance test. `hotspots` is therefore the number of distinct passing hotspots within the radius of at least one building counted in that row.
  - A building with a NULL `mb_code_2021`, or a code absent from `ref.mesh_block`, gets a NULL Postal Area. The query returns those as rows with NULL `poa_code_2021`, and the caller treats them as unassigned.
  - `passing` and `version_building` are `NOT MATERIALIZED`. The file's comments contain no bare percent sign, because psycopg parses the whole text.
- `src/fire_exposure/cli/exposure.py` (new) adds `fire-exposure exposure --date YYYY-MM-DD [--profile default] [--dsn DSN]`. `--dsn` defaults to `FIRE_EXPOSURE_DSN`.
  - A bad date, an unknown profile or a missing DSN exits 2 with a message on stderr and writes no `meta.run` row.
  - Otherwise it records one `manual` run with `partition_date` set to the day, and calls `compute_exposure` under `runlog.step(run, "exposure")`. Success prints `exposure <date> profile <name> building version <id>: <n> rows` and `unassigned buildings exposed: 1000 m <a>, 5000 m <b>, 10000 m <c>`, then exits 0.
  - Any failure, such as no loaded building version, marks the run `failed` at step `exposure`, prints the message and exits 1. A database error before the run starts also exits 1.
- `src/fire_exposure/runlog.py` gains `merge_counts(conn, run_id, counts)`. It runs `UPDATE meta.run SET counts = counts || <json>` in the caller's transaction and replaces stored keys of the same name by top-level key. It raises `LookupError` when no row matches. It does not touch a `Run` object.
- `pyproject.toml` and `uv.lock` add `shapely>=2.1,<3` and `pyproj>=3.7,<4` to the `dev` group only.
- Tests:
  - `tests/exposure_helpers.py` (new) builds mesh blocks, building versions with partitions and GiST indexes, buildings, hotspots, mask cells and the hand fixture, and reads back mart rows and a checksum of the mart tables.
  - `tests/test_exposure.py` (31 tests) covers the hand fixture, unassigned counts, the current view through compute, a newer empty version hiding older rows, the default version, a building near two hotspots counted once, a polygon edge inside the radius, 13 profile filter cases, reruns and stale rows, other dates, profile isolation, the date lock, rollback on failure, the connection guards, the percent-sign rule, and that the wheel ships `profiles.toml` and the transform.
  - `tests/test_exposure_schema.py` (4 tests) covers the tables, key, CHECKs, foreign key and the view.
  - `tests/test_exposure_config.py` (25 tests) covers the packaged file and each rejected file.
  - `tests/test_exposure_oracle.py` (2 tests) has the STRtree oracle on random data and the 9473 versus geography check.
  - `tests/test_cli_exposure.py` (7 tests) covers help, exit codes, output, the run row and the unassigned count reaching it.
  - `tests/test_runlog.py` gains four `merge_counts` tests: merging keys, rollback with the caller's transaction, an unknown run, and `finish` keeping merged keys that are also in `run.counts`.
- The hand fixture is one building version (`6001`, `6002` and `6003` are Postal Areas) and three hotspots, with coordinates in EPSG:9473 metres from an origin (X0, Y0) near 115.92 E 32.16 S.

  | Building | Position from origin | Postal Area |
  | --- | --- | --- |
  | 1 (point) | 500 m east | 6001 |
  | 2 (10 m square) | 3000 m east | 6001 |
  | 3 (point) | 12000 m east | 6001 |
  | 4 (point) | 20000 m east, 700 m north | 6002 |
  | 5 (point) | 20000 m east, 50000 m north | 6002 |
  | 6 (point) | 26000 m north | 6003 |

  | Hotspot | Position from origin |
  | --- | --- |
  | H1 | origin |
  | H2 | 20000 m east |
  | H3 | 30000 m north |

  Expected rows (Postal Area, radius, buildings, hotspots):

  | Postal Area | 1000 m | 5000 m | 10000 m |
  | --- | --- | --- | --- |
  | 6001 | 1, 1 | 2, 1 | 3, 2 |
  | 6002 | 1, 1 | 1, 1 | 1, 1 |
  | 6003 | none | 1, 1 | 1, 1 |

  That is 8 rows. Building 5 is never exposed. Building 3 is 12000 m from H1 and 8000 m from H2, so it enters at 10000 m through H2, which is why 6001 has 2 hotspots there. Deleting H2 and recomputing gives 6001 as 1, 1 at 1000 m, 2, 1 at 5000 m and 2, 1 at 10000 m, no 6002 rows, and 6003 unchanged.

## Why

- Buildings are counted by an `EXISTS` semi-join, not by building-hotspot pairs. A pair count counts a building once per hotspot near it, and a fire front has many hotspots, so the figure would measure hotspot density. The semi-join gives each building one vote per radius. The distinct hotspot count is a separate column.
- The Postal Area comes from each building's stored mesh block (the loader assigned it in S15) and a join to `ref.mesh_block`, not from a second spatial join against Postal Area polygons. The loader already fixed one mesh block per building with `ST_PointOnSurface`, and the mesh block carries its Postal Area, so a building has one Postal Area and the daily query does no polygon work.
- SP type 2 is kept and static sources are removed by the mask. The MODIS user guide says type 2 includes detections in urban land-cover pixels, which are real exposure cases. VIIRS SP files before May 2025 also mislabelled type 2. Dropping type 2 would drop those cases. The mask removes the static sources instead (industrial heat, flares), and it is empty until S28, so until then no static sources are removed. Types 1 (active volcano) and 3 (offshore or water) stay excluded.
- Unassigned buildings go to `meta.run.counts`, not the mart. A NULL cannot be part of a primary key, and an invented placeholder code such as `unassigned` would sit among real postcodes and be published. The run row still shows how many exposed buildings fell outside every Postal Area, per radius, so the loss is visible.
- The mart has no timestamp or run id, so a rerun on the same inputs gives byte-identical rows, which the design requires (design section on re-running, item 4). S18 adds `mart.exposure_history` with `run_id` and `computed_at`, and only when the content hash changes.
- The `exposure_computed` marker exists so the view can answer "which version is current for this date" from facts and not from the rows. Without it, a newer building version that found nothing exposed would write no daily rows, and the view would fall back to the older version's rows and show them as current. The marker records the compute, rows or not, and the foreign key from daily to computed keeps the two tables consistent.
- `passing` and `version_building` are `NOT MATERIALIZED` CTEs. A materialized CTE has no index, so PostgreSQL would scan it for every radius. Inlined, the planner can use the GiST index on `core.hotspot` and on the building partition. S20 compares this `EXISTS` form with a dissolved-buffer form, so this query is the baseline.
- Distances are EPSG:9473 metres (ADR 0003). The ST_DWithin plan can use the GiST index, and the arithmetic is planar. The planar distance differs from the geodesic one by 0.9 percent at Perth and 1.40 percent at 13.5 S. The test compares the two with a 1.5 percent band. Radii include geolocation error, so a 1.5 percent distance difference is below the noise.
- `shapely` and `pyproj` are in the `dev` group only. They are the independent oracle in tests and the pipeline does not import them, so the runtime image does not carry them.
- `runlog.merge_counts` extends S11 in a small way. `compute_exposure` needs to write counts inside its own transaction, and `runlog.finish` overwrites the stored counts with `run.counts` afterwards. The function merges by top-level key in the caller's transaction and leaves `run.counts` to the caller. The caller sets it after commit, so `finish` writes the same keys.

## How to check

Colima must be running. `scripts/db-up` is safe to repeat.

```
scripts/db-up
```

Expected: no output, exit 0.

```
uv run pytest -q tests/test_exposure.py tests/test_exposure_schema.py tests/test_exposure_config.py tests/test_exposure_oracle.py tests/test_cli_exposure.py tests/test_runlog.py
```

Expected output:

```
........................................................................ [ 79%]
...................                                                      [100%]
91 passed in 140.71s (0:02:20)
```

The timing varies. The count is 31 + 4 + 25 + 2 + 7 + 22.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected output:

```
All checks passed!
147 files already formatted
Success: no issues found in 28 source files
```

```
uv run fire-exposure exposure --help
```

Expected output:

```
 Usage: fire-exposure exposure [OPTIONS]

 Compute one UTC day of exposure for a filter profile.

╭─ Options ────────────────────────────────────────────────────────────────────╮
│ *  --date           <str>   UTC day to compute, as YYYY-MM-DD. [required]    │
│    --profile        <str>   Filter profile name. [default: default]          │
│    --dsn            <str>   PostgreSQL DSN; defaults to the                  │
│                             FIRE_EXPOSURE_DSN env var.                       │
│                             [env var: FIRE_EXPOSURE_DSN]                     │
│    --help           <bool>  Show this message and exit.                      │
╰──────────────────────────────────────────────────────────────────────────────╯
```

```
scripts/scan-identity
```

Expected: no output, exit 0.

## Likely questions

- Why not count building-hotspot pairs? One building near ten hotspots of the same fire would count ten times, so the number would track hotspot density and not the number of buildings at risk. The `EXISTS` test counts the building once per radius. Hotspot density is kept apart in the `hotspots` column.
- What does `hotspots` mean, and why is it 0 only in S17's rows? In a row it is the number of distinct passing hotspots within the radius of at least one building counted in that row, so every S16 row has at least 1. The transform uses `COALESCE(..., 0)` only as a guard. A 0 appears once S17 widens the mart to Postal Areas with no exposed building: those rows have `buildings_exposed` 0 and `hotspots` 0.
- Why is SP type 2 kept? The MODIS user guide says type 2 includes detections in urban land-cover pixels, which are the exposure cases the project exists to count, and older VIIRS SP files mislabelled type 2. The static-source mask removes the real non-fire sources instead. The mask is empty until S28, so until then static sources stay in.
- What happens to NT and SA buildings east of 129 E? The Western Australia bounding box of the OSM extract can include buildings across the border. `ref.mesh_block` holds only WA mesh blocks (the loader filters by `abs_state_code`), so those buildings have a NULL or unknown mesh block, get a NULL Postal Area and are counted in `unassigned_buildings_exposed` in `meta.run.counts` when a hotspot is near them. They never reach the mart.
- Why does the view need `exposure_computed`? The view picks the newest building version computed for each date. If a newer version found no exposed building, it wrote no daily rows, so reading the version from `exposure_daily` would keep showing the older version's rows as current. The marker records that the newer version was computed, so the view picks it and shows nothing for that date.
- How do reruns stay identical, and how does a deleted hotspot remove stale rows? The compute deletes every row for `(date, profile, version)` and inserts the fresh set in one transaction, and rows carry no timestamp. The same inputs give the same rows in the same key order. If a hotspot is deleted and the compute runs again, the old rows go with the delete and only rows the new data supports come back. The test checksums the mart before and after a rerun and checks the rows after deleting H2.
- Why a 1.5 percent band? The design allows for the difference between planar EPSG:9473 distance and geodesic distance. The measured error is 0.9 percent at Perth and 1.40 percent at 13.5 S, the northern edge of Western Australia, so 1.5 percent covers the state with a small margin. Radii are rounded bands that already include geolocation error, so this is smaller than the input uncertainty.
- Why does the oracle use 9473 coordinates directly? The oracle checks the SQL logic (the semi-join, the distinct hotspot count, the Postal Area grouping and the unassigned count) against shapely's STRtree, which works on planar coordinates. If the oracle reprojected, a projection difference could look like a logic bug. The separate geography test covers the 9473 distance question on its own. A distance within a 1e-6 m tie of a radius is rejected from the random data so the comparison cannot flip on floating point.
- What do S17, S18, S20 and S28 change next? S17 adds ABS dwellings, the OSM-per-dwelling ratio and rows for Postal Areas with no exposure, so `hotspots` can be 0. S18 adds `mart.exposure_history`, appended only when the content hash changes, so both the figure reported on the day and the final figure are kept. S20 compares this `EXISTS` query with a dissolved-buffer form. S28 fills `ref.static_heat_source` and adds its thresholds to `profiles.toml`, after which the mask removes static sources.
- What if two computes for the same date run together? The second waits on the date's advisory lock, the same one the hotspot loader takes, until the first commits. A test holds the lock from another connection and checks the compute blocks until it is released.
