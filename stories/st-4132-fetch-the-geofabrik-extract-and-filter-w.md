---
id: st-4132
title: Fetch the Geofabrik extract and filter WA buildings
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-18e2, st-d487]
touches: [.github/workflows/test.yml, data/SOURCES.md, docs/walkthroughs/14-osm-fetch.md, src/fire_exposure/cli/ref_fetch_osm.py, src/fire_exposure/sources/osm.py, src/fire_exposure/sql/migrations/1401_building_version.sql, tests/fixtures/osm/buildings.osm, tests/osm_helpers.py, tests/test_ci_config.py, tests/test_osm_fetch.py, tests/test_osm_fixture.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

- `src/fire_exposure/sources/osm.py`: resolve `https://download.geofabrik.de/australia-oceania/australia/australia-latest.osm.pbf` without downloading (on 2026-11-20 it answered 307 to a dated file, `australia-261119.osm.pbf`, 976,402,949 bytes; the old `australia-oceania/australia-latest.osm.pbf` path 308-redirects to it), then download the dated file (through `budget.py`, so `--yes` is needed) and `<dated name>.md5`. The `.md5` exists only for the dated name; the `-latest` `.md5` returns 404. Verify the md5; read the extract date from the downloaded file's `osmosis_replication_timestamp` header option (`osmium fileinfo -g header.option.osmosis_replication_timestamp`), raising `OsmHeaderError` when it is missing; `osmium extract --bbox` with the area bbox, then `osmium tags-filter` to `nwr/building` excluding `building=no`; land the filtered PBF under `raw/osm_buildings/<extract-date>/`.
- Migration: `ref.building_version` (version_id, extract_date, source_sha256, filtered_sha256, row_count null until S15 loads it). Fetching inserts one row.
- CLI: `fire-exposure ref fetch-osm [--yes]`.
- `osmium-tool` on lux: `brew install osmium-tool`, after reporting the download size in the walkthrough. Add it to the CI workflow setup. The image adds it in S23.
- Fixture: a small `.osm` XML with 6 buildings (2 closed ways, 1 multipolygon relation, 1 node, 1 `building=no`, 1 outside the bbox) plus 2 non-building ways that are not relation members, converted to PBF in the test with `osmium cat --output-header=osmosis_replication_timestamp=2026-11-19T20:21:22Z`. `tags-filter` also keeps objects the matches reference (the relation's member ways and every way's nodes).
- Tag caveats: `~/Documents/ZZ. Archive/Bushfire/scripts/20_exposure_assets.py`. Add the OSM row (ODbL, "© OpenStreetMap contributors") to `data/SOURCES.md`.

## Acceptance Criteria

- [ ] Without `--yes`, a fake 1 GB HEAD makes `fetch-osm` exit non-zero before downloading.
- [ ] With a fake opener that redirects `-latest` to a dated name, the client requests `<dated name>.md5`, never `australia-latest.osm.pbf.md5`.
- [ ] A wrong md5 raises `ChecksumMismatchError` and lands nothing.
- [ ] `osmium cat -f opl` on the filtered fixture contains the ids of the 4 expected buildings and none of: the `building=no` way, the out-of-bbox building, the 2 non-building ways.
- [ ] A fixture converted without the header option raises `OsmHeaderError`.
- [ ] A `ref.building_version` row records extract date 2026-11-19 from the fixture header (db test).
- [ ] `osmium --version` runs on lux, the CI workflow installs `osmium-tool`, and `actionlint` exits 0.
- [ ] `data/SOURCES.md` has an OSM row with licence ODbL.
- [ ] `docs/walkthroughs/14-osm-fetch.md` exists with the four walkthrough headings.

## Implementation Plan

# st-4132 plan: Geofabrik extract fetch and WA building filter

Verified in the story worktree (HEAD 8cfd44b). st-18e2 (CI) and st-d487 (budget.py, ABS fetch, landing.py, http.py) are merged. Nothing in the story contradicts the code.

## Findings that shape the plan

- `osmium` is not installed on lux (this host is lux). `actionlint` is installed. `brew info osmium-tool` shows 1.19.1 with deps boost and lz4.
- `http.fetch` reads a whole body into memory, so it cannot fetch the 976 MB extract. A streaming download to disk is needed. `http.fetch` is used only for the small `.md5` file.
- `budget.head` follows redirects, so resolving `-latest` needs its own no-follow HEAD in `osm.py`. `budget.estimate`, `Estimate.over` and `Estimate.report` are reused for the size guard on the dated URL.
- `landing.store_raw(dataset, as_of, name, data, paths=)` writes `raw/<dataset>/<%Y%m%dT%H%M%SZ>/<name>` plus a `.sha256` sidecar. `record_fetch` writes `meta.fetch_log`, and its `as_of` column is regex-checked to that stamp. Decision: land the filtered PBF with `as_of` set to the header `osmosis_replication_timestamp`. For the fixture this gives `raw/osm_buildings/20261119T202122Z/`, the extract date at store_raw's stamp precision. `landing.py` is not in the story's touches list and is left unchanged. State this in the walkthrough Why.
- Areas come from `fire_exposure.sources.firms.load_areas()`. `Area.bbox` is `Bbox(west, south, east, north)`, and the WA key is `wa`.
- Existing migrations are 0001, 0801 and 1001, so the new one is `1401_building_version.sql`.
- The CLI mirrors `cli/ref_fetch_abs.py`, with module-level `HEAD_OPENER` and `GET_OPENER`. Order: resolve, estimate, refuse without `--yes` before any GET or DB access, DSN check (exit 2), then work.
- `scripts/scan-identity` flags IP-like dotted quads, emails and `/Users/` paths. Keep them out of every tracked file, including the fixture XML and the walkthrough.
- S15 (st-5337) reads the filtered fixture PBF later, so fixture helpers must be reusable.

## Steps

1. Install osmium-tool on lux. Report the download size in the walkthrough first. Build `tests/fixtures/osm/buildings.osm` (6 buildings plus 2 non-building ways) and `tests/osm_helpers.py` (convert to PBF with or without the header option, fail-not-skip osmium check). Add the CI install step. Add the SOURCES row.
2. Add migration `src/fire_exposure/sql/migrations/1401_building_version.sql` creating `ref.building_version`.
3. Write `src/fire_exposure/sources/osm.py` with errors, `resolve_latest`, `require_osmium`, a streaming `download_file`, `parse_md5_file`, `read_extract_date`, `clip_and_filter`, `insert_building_version` and `fetch_osm`. Tests in `tests/test_osm_fetch.py`.
4. Write `src/fire_exposure/cli/ref_fetch_osm.py` with `fire-exposure ref fetch-osm [--yes] [--threshold-mb] [--dsn] [--area]`. CLI tests, the walkthrough `docs/walkthroughs/14-osm-fetch.md`, then run the gates.

## What each test proves (all in tests/test_osm_fetch.py unless noted)

- `test_resolve_latest_follows_redirect_without_download`: a fake opener raising HTTPError 307 with Location gives an `Extract` with the dated URL and `<dated>.md5`.
- `test_resolve_rejects_non_dated_location`: a bad Location raises FetchError.
- `test_md5_requested_for_dated_name_only` (AC2): across all fake-opener calls the md5 URL is `<dated>.md5` and never `australia-latest.osm.pbf.md5`.
- `test_over_threshold_refuses_without_yes` (AC1): a fake 1 GB HEAD gives a non-zero exit, no GET, and no DB or osmium use.
- `test_wrong_md5_raises_and_lands_nothing` (AC3): ChecksumMismatchError, no `raw/osm_buildings` directory, no `ref.building_version` row (db), and the downloaded source is deleted.
- `test_filtered_fixture_contents` (AC4): `osmium cat -f opl` on the filtered PBF contains the 4 expected buildings (2 ways, 1 relation, 1 node) and none of the `building=no` way, the out-of-bbox building or the 2 non-building ways. Objects are matched by type letter plus id at the start of an OPL line.
- `test_missing_header_raises` (AC5): a PBF converted without the option raises OsmHeaderError.
- `test_extract_date_from_header`: the header gives 2026-11-19T20:21:22Z.
- `test_building_version_row` (AC6, db): the end-to-end `fetch_osm` with fake openers serving the fixture PBF gives one row with extract_date 2026-11-19, 64-hex checksums, row_count NULL, a landed file with a sidecar, and one `meta.fetch_log` row. A rerun adds no second row.
- `test_migration_table_shape` (db): the constraints hold.
- `test_sources_row` (AC8): `read_rows` finds an OSM row with licence ODbL and the attribution.
- `tests/test_ci_config.py`: the workflow has an `osmium-tool` install step before the pytest step.
- AC7: `osmium --version` and `actionlint .github/workflows/test.yml` exit 0.
- AC9: the walkthrough has the four H2 headings.
- Gates: `uv run pytest -q` (Colima up, `scripts/db-up` run), `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity` printing nothing.

## Risks to verify with real osmium (not installed here, so these were not run)

- The `tags-filter` expression `nwr/building!=no` must exclude `building=no` objects. If the semantics differ, apply the exclusion another way (for example a second tags-filter pass) and keep the AC4 test green.
- `osmium extract --strategy=smart` is chosen so the multipolygon relation's member ways are completed. It needs sorted input, so the fixture must be sorted by type then id, with `version="1"` set.
- Filtered output must be deterministic so a rerun is a no-op in `store_raw`. If it is not, re-fetching an already landed extract needs a documented skip.

## Prompt guidance

Every task prompt below is self-contained. Common rules for each task: use TDD, run the gates, never edit `~/Documents/ZZ. Archive/Bushfire`, never put an absolute home path, IP, email or ssh user in tracked files, and do not commit unless the orchestrator says so.

## Implementation Notes

## Questions
