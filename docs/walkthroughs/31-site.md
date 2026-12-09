# 31 Site

## What changed

`fire-exposure publish` reads the exposure mart and writes the public site to a local directory. Nothing is uploaded. Copying the directory to S3 and wiring the command into Dagster belong to st-bd54, and the Terraform for S3 and CloudFront belongs to st-59bd.

New files:

- `src/fire_exposure/publish/__init__.py` exports `publish`, `PublishResult`, `PublishTargetError` and `build_files`.
- `src/fire_exposure/publish/queries.py` holds the read-only transaction and the typed `Snapshot` of everything the files need.
- `src/fire_exposure/publish/render.py` turns a `Snapshot` into bytes: the CSV and GeoJSON files, `status.json`, and the two pages from the templates.
- `src/fire_exposure/publish/site.py` holds the layout constants, `build_site`, `build_files`, `check_target`, `write_site` and `publish`.
- `src/fire_exposure/publish/sql/` holds the SQL: `exposure_rows.sql`, `poa_features.sql`, `postal_areas.sql`, `buffers.sql`, `hotspots.sql`, `last_daily_run.sql` and `verify_latest.sql`.
- `src/fire_exposure/publish/templates/` holds `index.html` and `status.html`.
- `src/fire_exposure/cli/publish.py` adds the command with `--out` (required) and `--dsn` (or `FIRE_EXPOSURE_DSN`).
- `tests/test_publish.py` tests the data files, the pages, the writer and the command.
- `docs/walkthroughs/31-site.md` is this note.

The output is exactly these files:

- `index.html`, the map page.
- `status.html` and `status.json`, the pipeline status.
- `data/exposure_latest.csv`, one row per Postal Area and radius for the latest date.
- `data/exposure_latest.geojson`, one feature per CSV row with the Postal Area outline.
- `data/buffers_latest.geojson`, one feature per configured radius.
- `data/postal_areas.geojson`, one feature per `ref.postal_area` row with only `poa_code_2021`, simplified at 100 m. It lists every Postal Area, including those with no exposure rows. The outlines are ABS ASGS data (CC BY 4.0) and carry no building data, so ADR 0004 holds.
- `data/history/YYYY-MM-DD.csv`, one file per date in the mart.

The CSV columns, in order, are `utc_date`, `poa_code_2021`, `radius_m`, `buildings_exposed`, `hotspots`, `abs_dwellings_exposed`, `osm_buildings_per_dwelling`, `filter_profile` and `building_version_id`. The GeoJSON properties of `exposure_latest.geojson` are the same nine fields. Each feature of `buffers_latest.geojson` has `radius_m` and `hotspots`, and a null geometry when no hotspot passes the filter.

`index.html` fetches the data files, so opening it from disk does not work. Serve the directory over http. The hotspots layer for the latest date is embedded in `index.html`, so the file list above stays exact.

The command prints `published N files to <out>` and `latest date: YYYY-MM-DD` (or `latest date: none`). It exits 0 on success, 1 on a database error and 2 on a usage error: a missing `--out`, no DSN, or an output directory that holds foreign files.

## Why

- The rows come from `mart.exposure_current`, so each date has one answer: the profile default and the newest building version. Reading `mart.exposure_daily` directly would publish one row per building version.
- All reads run in one `REPEATABLE READ` read-only transaction, so the CSV, the GeoJSON, the status and the page agree even if a run lands while the command is reading.
- The passing-hotspot filter is copied from `sql/transforms/exposure_daily.sql` into `publish/sql/buffers.sql` and `hotspots.sql`, with a comment naming the source. The transform file is outside this story. `test_publish_filter_matches_transform` seeds passing and failing hotspots and checks that the publish filter keeps the same set of ids as the transform, so the two cannot drift apart unnoticed.
- Only per-postcode aggregates are published, as ADR 0004 (`docs/decisions/`) requires. No file holds an `osm_id` or a building geometry. Tests check every file for `osm_id`, for the coordinates of the seeded buildings and for any geometry other than Postal Area polygons, buffer polygons and hotspot points.
- The bytes are deterministic. No file carries a publish timestamp, JSON keys are sorted with compact separators, floats are written with `repr`, CSV lines end in a newline, and every query has an explicit `ORDER BY`. Publishing twice from the same database gives identical files, so a later upload step can skip unchanged files.
- The writer builds a staging directory next to the target and renames it over the target. If a write fails, the staging directory is removed and the previous site stays. The target check refuses a directory holding anything outside the published layout, and any symlink, so the command never deletes foreign files.
- Postal Area outlines are simplified in two steps: 100 m in EPSG:9473 (ADR 0003), then transformed to EPSG:4326 and written with 6 decimal degrees. Simplifying in the metric CRS keeps the tolerance meaningful, and 6 decimals is about 0.1 m, so rounding adds nothing visible.
- The extent test compares against `ref.postal_area` and allows 1e-6 degrees. Postal Area 0872 crosses into the NT and SA, so a test that expected every outline to sit inside WA would fail on correct output.
- MapLibre GL JS 4.7.1 is pinned from unpkg without an SRI hash. See the questions below. The page layout is adapted from `Bushfire/src/bushfire/warning/webmap.py` at 4fcbdce.

## How to check

Run from the repository root with Colima running.

```text
scripts/db-up
uv run pytest tests/test_publish.py -q
```

Expected: all tests pass. They cover the file set, the CSV and GeoJSON content against the mart, the filter alignment test, privacy, determinism, the empty mart, the pages, the target check, a failed write and the command's exit codes.

```text
uv run fire-exposure publish --out /tmp/site --dsn postgresql://user@host:5432/db
```

Replace the DSN with the local database. Expected output: `published N files to /tmp/site` and `latest date: YYYY-MM-DD`, or `latest date: none` for an empty mart.

```text
ls -R /tmp/site
head -1 /tmp/site/data/exposure_latest.csv
```

Expected: the files listed above, and the header `utc_date,poa_code_2021,radius_m,buildings_exposed,hotspots,abs_dwellings_exposed,osm_buildings_per_dwelling,filter_profile,building_version_id`.

```text
python -m http.server -d /tmp/site 8000
```

Open `http://localhost:8000/` in a browser. Expected: the map with the Postal Area shading, the buffer outlines, the hotspot points, and a link to the status page. MapLibre and the OpenStreetMap tiles need internet access.

Determinism and replacement:

```text
uv run fire-exposure publish --out /tmp/site-a --dsn postgresql://user@host:5432/db
uv run fire-exposure publish --out /tmp/site-b --dsn postgresql://user@host:5432/db
diff -r /tmp/site-a /tmp/site-b
```

Expected: `diff` prints nothing. Running the command again with `--out /tmp/site-a` replaces the directory. Putting any other file in `/tmp/site-a` first makes the command exit 2 and name that file.

## Likely questions

- Why not dbt, or `ST_AsGeoJSON` assembled in Python? ADR 0002 keeps the project to plain SQL. The SQL does the geometry work in PostGIS, where the simplification and the CRS change belong, and Python only serialises the rows with a fixed key order and fixed float formatting.
- Why one radius filter on the map instead of three layers? The buffers file has one feature per radius and each exposure feature carries its `radius_m`, so the page switches radius with a filter on that property over one source. Three layers would repeat the same data and the same styling.
- Why does the status page credit DEA? The status page shows the weekly check of FIRMS against DEA Hotspots, which Geoscience Australia publishes under CC BY 4.0. The licence asks for the credit, and `data/SOURCES.md` records it.
- What happens with an empty mart? Every file is still written. The CSV holds only the header, `exposure_latest.geojson` has no features, each radius in `buffers_latest.geojson` has zero hotspots and a null geometry, `postal_areas.geojson` still holds whatever `ref.postal_area` has, no history files are written, and the page says there is no data yet. The command prints `latest date: none` and exits 0.
- Why are dates shown in AWST? The readers are in WA. Exposure dates are UTC days, so the page states the AWST window each day covers (08:00 to 08:00), and timestamps on the status page are shown in AWST. The stored data and the CSV stay in UTC.
- Why no SRI hash on MapLibre? The version is pinned to 4.7.1, so the URL names one release. A hash would need to be computed and checked in with the page, and nothing in the repository does that yet. The page handles no secrets and the data files are public aggregates. Add a hash when the page is built by a release step.
- How does an edited reference table show up? Publishing reads the mart, and the mart is computed from the reference tables. After editing a reference table, recompute the exposure for the affected dates and run `publish` again.
