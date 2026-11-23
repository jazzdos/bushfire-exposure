---
id: st-dcd8
title: Add the Wooroloo golden-run regression fixture
type: feature
epic: st-1380
priority: P1
depends_on: [st-06f9]
touches: [docs/walkthroughs/29-golden-run.md, pyproject.toml, scripts/make_golden_fixture.py, src/fire_exposure/cli/demo.py, src/fire_exposure/cli/hotspots.py, src/fire_exposure/demo.py, tests/fixtures/golden_wooroloo/NOTICE.md, tests/fixtures/golden_wooroloo/firms/MODIS_SP_2021-02-01.csv, tests/fixtures/golden_wooroloo/firms/VIIRS_NOAA20_SP_2021-02-01.csv, tests/fixtures/golden_wooroloo/firms/VIIRS_NOAA20_SP_2021-02-02.csv, tests/fixtures/golden_wooroloo/firms/VIIRS_NOAA20_SP_2021-02-03.csv, tests/fixtures/golden_wooroloo/firms/VIIRS_SNPP_SP_2021-02-01.csv, tests/fixtures/golden_wooroloo/firms/VIIRS_SNPP_SP_2021-02-02.csv, tests/fixtures/golden_wooroloo/firms/VIIRS_SNPP_SP_2021-02-03.csv, tests/fixtures/golden_wooroloo/manifest.json, tests/fixtures/golden_wooroloo/ref_building.csv.gz, tests/fixtures/golden_wooroloo/ref_mesh_block.csv.gz, tests/fixtures/golden_wooroloo/ref_postal_area.csv.gz, tests/fixtures/golden_wooroloo/ref_static_heat_source.csv.gz, tests/test_golden_run.py, tests/test_golden_run/test_golden_mart_matches_stored_output.yml, tests/test_make_golden_fixture.py, uv.lock]
exclusive: false
created: 2026-11-20
updated: 2026-11-23
---
## Description

Design section 8 (Golden run). From luminosity's data, extract a clip around Wooroloo (about 116.20 to 116.45 E, 31.70 to 31.90 S): FIRMS SP rows from 2021-01-31 to 2021-02-06, the OSM buildings in the clip, and the mesh blocks and Postal Areas touching it. If the clip exceeds the size limit, shrink it around the townsite and state the final bbox in `NOTICE.md`; store geometries as gzipped WKB. Commit them under `tests/fixtures/golden_wooroloo/` with a `NOTICE.md`, plus `scripts/make_golden_fixture.py`, which regenerates them on lux by streaming `COPY (...) TO STDOUT` through `docker -H ssh://luminosity exec -T fire-exposure-postgis-1 psql -U postgres exposure` (PostGIS publishes no port). This is the first Python file in `scripts/`, so add `scripts` to `[tool.mypy] files` in `pyproject.toml` (design section 8).

`src/fire_exposure/demo.py` holds the fixture loader the golden test uses, and `fire-exposure demo [--dsn]` (default: the `scripts/db-up` server) creates a `demo` database, migrates it, loads the fixture, runs exposure for each date and prints the Postal Areas with exposed buildings. It makes no network call, so a fresh clone without a MAP_KEY can run it (S35). A `db` test loads the fixtures into an empty test database, runs hotspots, exposure and history for each date, and compares `mart.exposure_daily` with stored expected output through `pytest-regressions` (dev dependency). Pattern: `~/Documents/swan-wetland-change/tests/test_golden_run.py`.

## Acceptance Criteria

- [ ] `du -sk tests/fixtures/golden_wooroloo` reports under 2048.
- [ ] `NOTICE.md` names ODbL for the OSM data, CC BY 4.0 for the ABS data and the NASA FIRMS attribution.
- [ ] The golden test passes; changing one fixture hotspot's coordinates makes it fail (shown in the walkthrough).
- [ ] Two consecutive runs produce byte-identical output.
- [ ] `fire-exposure demo` with an HTTP opener that raises on any call exits 0 and prints the Postal Area containing the Wooroloo townsite (db test).
- [ ] `[tool.mypy] files` in `pyproject.toml` is `["src", "scripts"]` and `uv run mypy` exits 0.
- [ ] `docs/walkthroughs/29-golden-run.md` exists with the four walkthrough headings.

## Implementation Plan

# Plan for st-dcd8 (S29): Wooroloo golden run

All paths are relative to the story worktree. Verified in the worktree and read-only on luminosity before writing this plan.

## Verified facts that shape the plan

1. The spec's extraction form fails. `docker -H ssh://luminosity exec -T ...` errors with "unknown shorthand flag: 'T'" because `-T` belongs to `docker compose exec`, not `docker exec`. `docker -H ssh://luminosity exec -i fire-exposure-postgis-1 psql -U postgres exposure -At -c "..."` works from this machine. The script uses `-i` (no tty). Record this deviation, and the reason, in the walkthrough and a comment in the script. No fallback to `ssh luminosity 'docker exec ...'` is needed.
2. The clip is tiny, so no shrinking is needed. In 116.20 to 116.45 E, 31.90 to 31.70 S on luminosity: 755 SP rows (2021-02-01: MODIS 56, VIIRS_NOAA20 427, VIIRS_SNPP 248; 02-02: 17 + 8; 02-03: 6 + 8; no rows on 01-31 and 02-04 to 02-06), 781 buildings of building_version 1 (extract_date 2026-11-21, source_sha256 96c8b54f..., filtered_sha256 1e5ac5c6..., row_count 388631), 211 mesh blocks (about 10.7k vertices), 7 Postal Areas (6074, 6082, 6083, 6556, 6558, 6560, 6562; all small), and 0 ref.static_heat_source rows. Expect well under 1 MB. The final bbox is the requested one; NOTICE.md states it.
3. Hotspot step. `cli/hotspots.py::_load(conn, run, request, paths)` reads the newest landed body of a sensor-day through `meta.fetch_log` (dataset `firms_<source lower>`, path ending `/<SOURCE>_<YYYY-MM-DD>.csv`), checks the file sha256, then runs `parse_hotspots` and `replace_slice`. It needs no network and no MAP_KEY. So the golden run lands FIRMS-shaped CSV bodies into a temp landing root with `landing.store_raw` plus `landing.record_fetch`, and then calls the project's own load step. Fixture hotspots are therefore stored as FIRMS-shaped CSV (`firms/<SOURCE>_<date>.csv`, plain text so they diff and a coordinate edit is a one-line change). Hotspot rows are never inserted into core.hotspot directly.
4. Core.hotspot stores MODIS `confidence` as the raw text (for example "100") and VIIRS as l/n/h, with `type` always set for SP rows and brightness columns populated for the right family, so a FIRMS CSV can be rebuilt losslessly from core.hotspot.
5. Under profile `default`, `apply_static_mask = true`, so exposure reads ref.static_heat_source. The clip has 0 intersecting cells; the fixture still carries `ref_static_heat_source.csv.gz` (header only) and the loader loads it, so the post-mask pipeline runs. NOTICE.md says the clip holds no masked cell.
6. The test database fixture is `db_dsn` (a fresh `t_<uuid>` database per db-marked test, with SRID 9473 registered). Migration 0001 also registers 9473 and creates postgis. Tests import helpers as `import exposure_helpers as eh` (no tests/__init__.py). pytest-regressions' default directory for `tests/test_golden_run.py` is `tests/test_golden_run/`.
7. No migration is needed (slot would be 2901).

## Fixture layout, `tests/fixtures/golden_wooroloo/`

- `manifest.json`: bbox (west, south, east, north), dates, sources, building_version (extract_date, source_sha256, filtered_sha256), abs_edition, state_code, row counts per file. Sorted keys, no timestamps.
- `firms/<SOURCE>_<YYYY-MM-DD>.csv` for each non-empty (source, date): sources VIIRS_SNPP_SP, VIIRS_NOAA20_SP, MODIS_SP; FIRMS column order per `required_columns` in `sources/firms_parse.py`; ordered by acquired_at, hotspot_id.
- `ref_building.csv.gz` (osm_type, osm_id, building, mb_code_2021, geom_wkb_hex), `ref_mesh_block.csv.gz` (mb_code_2021, mb_category, state_code, dwellings, persons, poa_code_2021, geom_wkb_hex), `ref_postal_area.csv.gz` (poa_code_2021, geom_wkb_hex), `ref_static_heat_source.csv.gz` (cell_id, reason, geom_wkb_hex). Geometry is EPSG:9473 WKB as lowercase hex (`encode(ST_AsBinary(geom),'hex')`), the whole CSV gzipped with mtime 0 and no filename in the header. Every COPY has an ORDER BY on the primary key. No built_at or loaded_at columns.
- `NOTICE.md`.

## Steps

1. Batch 1, `scripts/make_golden_fixture.py` and `[tool.mypy] files = ["src", "scripts"]` in `pyproject.toml`. The script is strict-typed, stdlib only. It runs `docker -H ssh://luminosity exec -i -e PGOPTIONS=-cdefault_transaction_read_only=on fire-exposure-postgis-1 psql -U postgres exposure -X -q -v ON_ERROR_STOP=1 -c "COPY (<select>) TO STDOUT WITH (FORMAT csv, HEADER true)"` through `subprocess` with an argument list, so there is no shell. It writes the layout above to `--out` (default `tests/fixtures/golden_wooroloo`), and has a `--check` mode that regenerates into a temp dir and compares sha256 of every file. Test: `tests/test_make_golden_fixture.py` (non-db, offline) imports the script by path with `importlib` and checks the pure parts: the SELECT builders contain `ORDER BY`, the gzip writer yields identical bytes twice and has no filename or mtime in its header, and the hotspot CSV column order matches `required_columns` for each source. The live extraction is run once by hand and its output committed; the sha256 listing of two consecutive runs goes in the walkthrough. Also add `NOTICE.md` (ODbL 1.0 for OSM, CC BY 4.0 for ABS, the NASA FIRMS acknowledgement, source releases, final bbox, the empty static mask statement).
2. Batch 2, `pytest-regressions` via `uv add --dev pytest-regressions` (changes pyproject.toml and uv.lock). New `src/fire_exposure/demo.py` (fixture loader plus pipeline driver), new `src/fire_exposure/cli/demo.py` (`register(app)`, command `demo`), a public `load_landed` wrapper in `src/fire_exposure/cli/hotspots.py`, and `tests/test_golden_run.py` with its stored expected output in `tests/test_golden_run/`. The tests, all `@pytest.mark.db`:
   - `test_golden_mart_matches_stored_output` proves the whole pipeline (FIRMS-shaped files, hotspot load, exposure, history) gives the stored `mart.exposure_daily` rows for 2021-01-31 to 2021-02-06, plus the history version rows.
   - `test_two_runs_are_byte_identical` proves two pipeline runs in two fresh databases serialise to identical bytes.
   - `test_changed_hotspot_coordinate_fails_regression` proves the regression catches a change: it copies the fixture to tmp_path, moves the hotspot nearest the townsite 0.5 degrees east in its CSV, runs the pipeline and expects the regression check to fail.
   - `test_wooroloo_postal_area_figure` asserts POA 6558, 1000 m, 2021-02-01 is present with buildings_exposed and hotspots > 0.
   - `test_demo_makes_no_network_call_and_prints_6558` proves `fire-exposure demo` exits 0 offline and prints 6558.
   - Non-db tests: demo option validation and a missing fixture directory error.
3. Batch 3, `docs/walkthroughs/29-golden-run.md` and the final gates.

## Design of demo.py

- `FIXTURE_DIR` is resolved from the repository checkout (`Path(__file__).parents[2] / "tests" / "fixtures" / "golden_wooroloo"`); `--fixture` overrides it, and a missing directory is a clean exit-1 message (the package is run from a checkout, as the spec puts the fixture under tests/).
- `load_reference(conn, fixture_dir)`: reads each gz CSV, `COPY`s into a temp text table, then `INSERT ... SELECT ST_SetSRID(ST_GeomFromWKB(decode(geom_wkb_hex,'hex')),9473)` (mesh blocks and postal areas through `ST_Multi`). It inserts a `ref.building_version` row from manifest values (real source and filtered sha256), creates partition `ref.building_v<id>` with its gist index (same SQL as `tests/exposure_helpers.add_building_version`), loads buildings, and sets `row_count`.
- `land_firms(conn, fixture_dir, paths)`: for each CSV calls `landing.store_raw("firms_" + source.lower(), FIXED_STAMP, name, bytes, paths=paths)` and `landing.record_fetch(...)` with a fixed aware datetime and a fixed non-secret URL (`https://firms.invalid/fixture/<name>`), `paths` being a `Paths` under a TemporaryDirectory. Nothing touches the real data or log roots.
- `run_pipeline(dsn, fixture_dir, dates)`: per date, `runlog.start(conn, "manual", day)`, `hotspots.load_landed(...)` with an explicit-sensor `Request` for sensors that have a file that day (`firms.load_areas()["wa"]`, `key=None`, `explicit_sensors=True`), then `compute_exposure(conn, run, day)` which also appends history, then `runlog.finish`.
- `cli/demo.py`: `fire-exposure demo [--dsn] [--database demo] [--fixture PATH]`. The default `--dsn` is `postgresql://postgres@127.0.0.1:55432/postgres` (the `scripts/db-up` server, a constant in the module). It connects to the server DSN, `DROP DATABASE IF EXISTS <identifier> WITH (FORCE)` then `CREATE DATABASE`, migrates, loads the fixture, runs the pipeline, and prints one line per Postal Area, radius and date with exposed buildings (`date  POA  radius_m  buildings  hotspots`). It validates `--database` as a simple identifier. It never reads FIRMS_MAP_KEY, never uses `http.py`, and calls no opener.

## Gates (batch 3)

`uv run pytest -q` (about 14 minutes, Colima running and `scripts/db-up`), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (must still print exactly the 6 existing lines, all in stories/), and `du -sk tests/fixtures/golden_wooroloo` under 2048.

## Implementation Notes

- 2026-11-23T06:29:14.132Z: Heartbeat 06:29Z: planning or build-flow in progress.
- 2026-11-23T07:09:14.336Z: Heartbeat 07:09Z: planning or build-flow in progress.
- 2026-11-23T07:49:14.528Z: Heartbeat 07:49Z: planning or build-flow in progress.

## Questions
