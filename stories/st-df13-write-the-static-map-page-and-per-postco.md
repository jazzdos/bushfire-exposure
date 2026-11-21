---
id: st-df13
title: Write the static map page and per-postcode downloads
type: feature
epic: st-074d
priority: P2
depends_on: [st-c9f1, st-f4a6]
touches: [docs/walkthroughs/31-site.md, src/fire_exposure/cli/publish.py, src/fire_exposure/publish/__init__.py, src/fire_exposure/publish/queries.py, src/fire_exposure/publish/render.py, src/fire_exposure/publish/site.py, src/fire_exposure/publish/sql/buffers.sql, src/fire_exposure/publish/sql/exposure_rows.sql, src/fire_exposure/publish/sql/hotspots.sql, src/fire_exposure/publish/sql/last_daily_run.sql, src/fire_exposure/publish/sql/poa_features.sql, src/fire_exposure/publish/sql/verify_latest.sql, src/fire_exposure/publish/templates/index.html, src/fire_exposure/publish/templates/status.html, tests/test_publish.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 3 (item 5) and section 4 (Publishing). `fire-exposure publish --out DIR` writes:

- `index.html`: MapLibre GL JS from a pinned CDN version; a Postal Area choropleth of `buildings_exposed` for the latest date with a radius switch; a hotspots layer; dates shown in AWST; attribution for OSM (ODbL), NASA FIRMS and the ABS (CC BY 4.0). Layout reference: `~/Documents/ZZ. Archive/Bushfire/src/bushfire/warning/webmap.py`.
- `data/exposure_latest.csv`, `data/exposure_latest.geojson` (Postal Area polygons simplified for the web, EPSG:4326), `data/buffers_latest.geojson` (one dissolved buffer per radius around the latest date's passing hotspots, simplified, EPSG:4326, shown as a map layer) and `data/history/YYYY-MM-DD.csv`.
- All exposure rows come from `mart.exposure_current` (epic E3), so each date publishes one answer: profile `default` and the newest building version computed for it.
- `status.json` and `status.html`: last run, freshness, latest DEA verify result.

Columns are limited to aggregates: utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling, filter_profile, building_version_id.

## Acceptance Criteria

- [ ] Publishing from a seeded test database writes exactly the listed files (db test).
- [ ] The CSV header equals the listed columns in order.
- [ ] Every `exposure_latest.geojson` feature has `poa_code_2021` and the count properties, and all coordinates fall inside the extent of `ref.postal_area` transformed to EPSG:4326 (not the WA bbox: Postal Area 0872 crosses into the NT and SA) (db test).
- [ ] `buffers_latest.geojson` has one feature per configured radius, each with a `radius_m` property (db test).
- [ ] With rows for one date under two building versions, the CSV holds only the newer version's rows (db test).
- [ ] `index.html` contains `OpenStreetMap contributors`, `ODbL`, `NASA FIRMS` and `Australian Bureau of Statistics`.
- [ ] A test asserts no output file contains an `osm_id` key or a building geometry.
- [ ] Publishing twice from the same database gives byte-identical files (db test).
- [ ] `docs/walkthroughs/31-site.md` exists with the four walkthrough headings.

## Implementation Plan

# Plan for st-df13: static map page and per-postcode downloads

All pointers were verified in the worktree. `mart.exposure_current` (1701), `meta.verify_latest` (3001), `ref.postal_area`, `compute_exposure(conn, run, utc_date, building_version_id=...)`, `load_config().radii_m`, `freshness.newest_hotspot` and the helpers in `tests/exposure_helpers.py` all exist as the story says. The archive file `Bushfire/src/bushfire/warning/webmap.py` last changed at 4fcbdce, so the provenance sha is correct. `tzdata` is in `uv.lock` as a non-Windows dependency, so `zoneinfo.ZoneInfo("Australia/Perth")` works.

Touches extension (named explicitly): the story touches list covers `src/fire_exposure/publish/**` (including `sql/` and `templates/` subdirectories there, which ship in the wheel), `src/fire_exposure/cli/publish.py`, `tests/test_publish.py` and `docs/walkthroughs/31-site.md`. No fixture files are needed, so `tests/fixtures/publish/**` is not used. Do not touch `orchestration/`, `cli/__init__.py`, migrations, `exposure_daily.sql` or `pyproject.toml`. Implementers leave all changes uncommitted.

## Decisions (from the orchestrator, carried into the batches)

- The output set is exactly: `index.html`, `status.json`, `status.html`, `data/exposure_latest.csv`, `data/exposure_latest.geojson`, `data/buffers_latest.geojson`, and `data/history/YYYY-MM-DD.csv` for every date in `mart.exposure_current`.
- The hotspots layer has no file. The latest date's passing hotspots (points in 4326; properties `acquired_at` in UTC, `sensor`, `confidence`, `frp`) are embedded in `index.html` as `<script id="hotspots" type="application/json">`.
- Latest date is `max(utc_date)` of `mart.exposure_current`. With an empty mart every file is still written (header-only CSVs, empty FeatureCollections, buffers with null geometry, no history files, page says no data yet).
- `exposure_latest.geojson` has one feature per CSV row. Properties equal the CSV columns. Geometry is the Postal Area simplified in 9473 (`POA_SIMPLIFY_M = 100`), transformed to 4326, coordinates to 6 decimals via `ST_AsGeoJSON(geom, 6)`. A Postal Area with no `ref.postal_area` row gets a null geometry (LEFT JOIN), so the feature count still equals the CSV row count.
- `buffers_latest.geojson` always has one feature per configured radius with `radius_m` and `hotspots` (the count of passing hotspots for the date). Geometry is the dissolved buffer, simplified (`BUFFER_SIMPLIFY_M = 100`), 4326, 6 decimals, or null with no passing hotspots.
- The passing-hotspot filter is copied from the CTE `passing` in `src/fire_exposure/sql/transforms/exposure_daily.sql` into publish SQL files, each with a comment naming the source file. Parameters come from the `default` `FilterProfile` in `load_config()`.
- Determinism: explicit ORDER BY everywhere; CSV via `csv.writer` with `lineterminator="\n"`, empty cell for NULL, floats as `repr`; JSON with `sort_keys=True`, `separators=(",", ":")`, trailing newline; no wall-clock publish time in any file.
- All reads run in one `BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY` transaction (explicit statements on the autocommit connection, `ROLLBACK` in a `finally`).
- Writes are atomic: build in a staging dir next to `--out`; if `--out` exists, remove it only when it holds nothing but published-layout paths (else exit 2); then rename the staging dir into place.
- CLI: `fire-exposure publish --out DIR [--dsn]`; prints the file count and latest date; exit 0, 1 on database errors (DSN and password scrubbed), 2 on usage errors.

## Module layout

- `src/fire_exposure/publish/__init__.py` re-exports `publish`, `build_files`, `write_site`, `PublishResult`, `LAYOUT` helpers.
- `src/fire_exposure/publish/sql/exposure_rows.sql`, `poa_features.sql`, `buffers.sql`, `hotspots.sql`: named-placeholder SQL, no stray percent signs (comments follow the same rule).
- `src/fire_exposure/publish/queries.py`: `Snapshot` dataclass and `read_snapshot(conn, config)`.
- `src/fire_exposure/publish/render.py`: pure functions turning a `Snapshot` into the bytes of each file.
- `src/fire_exposure/publish/templates/index.html`, `status.html`: static templates with `__NAME__` placeholders (no f-strings, since they hold JS braces).
- `src/fire_exposure/publish/site.py`: `build_files(conn) -> dict[str, bytes]`, `check_target(out)`, `write_site(files, out)`, `publish(conn, out) -> PublishResult`.
- `src/fire_exposure/cli/publish.py`: `register(app)`.

## Steps

1. Batch 1, data layer and data files (`queries.py`, SQL files, `render.py` data functions, `build_files` returning the data files plus placeholder pages, tests for CSV, GeoJSON, version choice, filter behaviour, privacy, determinism).
2. Batch 2, pages (`templates/`, `render.py` page functions, status JSON and HTML, tests for attribution strings, status content, empty mart, page embeds).
3. Batch 3, atomic writer, CLI, walkthrough (`site.py` write functions, `cli/publish.py`, `docs/walkthroughs/31-site.md`, tests for exact file set on disk, foreign-file refusal, CLI exit codes, byte-identical double publish on disk), then full gates and `scripts/scan-identity`.

## What each test proves (all in `tests/test_publish.py`; db tests carry `@pytest.mark.db` and use `db_dsn`)

- exact file set: publishing from a seeded DB writes exactly the listed files (and a history file per date).
- CSV header equals `utc_date,poa_code_2021,radius_m,buildings_exposed,hotspots,abs_dwellings_exposed,osm_buildings_per_dwelling,filter_profile,building_version_id`.
- geojson properties and extent: every feature has `poa_code_2021` and the count properties; every coordinate lies within `ST_Extent(ST_Transform(geom, 4326))` of `ref.postal_area` (tolerance 1e-6 degrees), using a Postal Area polygon wider than any WA bbox assumption.
- buffers: one feature per configured radius with `radius_m`; null geometry on a date with no passing hotspots.
- two building versions for one date: CSV holds only the newer version's rows.
- failing hotspots (VIIRS confidence `l`, hotspot inside a `ref.static_heat_source` cell) are excluded from buffers, from the `hotspots` count and from the embedded hotspots layer.
- `index.html` contains `OpenStreetMap contributors`, `ODbL`, `NASA FIRMS`, `Australian Bureau of Statistics`; the pinned MapLibre URL; no network access in tests.
- privacy: no output file contains `osm_id` or building geometry (assert the key is absent in every file, and that no building point coordinates appear).
- determinism: building files twice, and publishing twice to disk, gives byte-identical files; no timestamp of publish.
- status: `status.json` content for a seeded daily run and verify rows; null fields with none; `status.html` shows AWST times.
- atomic writer: refuses (exit 2) an `--out` holding a foreign file and leaves it untouched; replaces a previous publish; leaves no staging directory on failure.
- CLI: exit 0 output, exit 2 without `--out` or DSN, exit 1 on an unreachable DB with the DSN password absent from output.

## Implementation Notes

- 2026-11-21T17:48:32.439Z: Built via kit:build-flow in 3 serial batches (data layer and data files; pages and status files; atomic writer, publish CLI and walkthrough 31), all reviewed clean. Final verification: 913 passed, 3 deselected; ruff check, ruff format --check and mypy clean. Commit 3e6eadf. Orchestrator deviations: split the planner's single batch into three serial batches; replaced a privacy test that banned the word 'building' (the published columns contain it) with geometry-type and building-coordinate checks. The page JS was syntax-checked with node --check but not run in a browser. Nothing is uploaded; S3 and Dagster wiring stay with st-bd54 and st-59bd.

## Questions
