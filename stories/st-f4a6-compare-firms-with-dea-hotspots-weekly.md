---
id: st-f4a6
title: Compare FIRMS with DEA Hotspots weekly
type: feature
epic: st-074d
priority: P2
depends_on: [st-47d3, st-b2da]
touches: [data/SOURCES.md, docs/walkthroughs/30-dea-verify.md, src/fire_exposure/checks.toml, src/fire_exposure/cli/verify_dea.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/steps.py, src/fire_exposure/sources/dea.py, src/fire_exposure/sql/migrations/3001_verify.sql, src/fire_exposure/verify.py, tests/fixtures/dea/README.md, tests/fixtures/dea/wfs_empty.json, tests/fixtures/dea/wfs_page1.json, tests/fixtures/dea/wfs_page2.json, tests/fixtures/dea/wfs_verify.json, tests/test_dea_verify.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 7 (Weekly check against DEA Hotspots).

- `src/fire_exposure/sources/dea.py`: DEA Hotspots WFS `https://hotspots.dea.ga.gov.au/geoserver/public/wfs`, layer `public:hotspots`, GeoJSON output, paged with `count` and `startIndex` (WA had 32,744 detections across all products in two days in November 2026). CQL filter: `BBOX(geometry,<w>,<s>,<e>,<n>,'EPSG:4326')` (the trailing CRS is required: without it the same query returned 0 rows on 2026-11-20), `datetime` in the window, `product = 'AFIMG'` (VIIRS 375 m, the FIRMS-comparable product; DEA also serves `AFMOD` 750 m, `LANDGATE VIIRS` and Himawari `BRIGHT AHI`), and `satellite IN ('NOAA 20', 'NOAA 21')`, mapped from FIRMS `N20` and `N21`. Pattern: `~/Documents/ZZ. Archive/Bushfire/src/bushfire/io/dea_hotspots.py`. Responses land as raw files.
- Migration: `meta.verify` (run_id, window_start, window_end, sensor, firms_count, dea_count, matched, match_rate, outcome pass/advisory/missed).
- Matching in SQL: a FIRMS VIIRS detection matches a DEA detection from the same satellite within 1 km and 30 minutes.
- Outcome: pass at a match rate of 0.9 or more, advisory below (initial threshold in `checks.toml`). A run that cannot fetch its window writes `missed`. DEA's WFS returned detections from June 2025 on 2026-11-20, so each run also re-checks any `missed` window from the previous 8 weeks; `meta.verify` stays append-only and the newest row for a window wins.
- Dagster weekly job (Mondays 03:13 UTC) and `fire-exposure verify-dea`. Record the DEA Hotspots licence in `data/SOURCES.md`.

## Acceptance Criteria

- [ ] A fixture WFS response and fixture FIRMS rows give the hand-computed matched count and match rate (db test).
- [ ] A FIRMS detection 1.2 km or 31 minutes from its DEA pair does not match (db test).
- [ ] A fetch failure writes a `missed` row and the command exits with the advisory code (db test).
- [ ] After a `missed` row for last week, a run with a working fake WFS writes a new row for that window as well as for the current week (db test).
- [ ] A fake WFS serving two pages is read to the end, and the request's CQL contains `'EPSG:4326'` and `product = 'AFIMG'`.
- [ ] A test shows the weekly schedule fires on Mondays at 03:13 UTC.
- [ ] `docs/walkthroughs/30-dea-verify.md` exists with the four walkthrough headings.

## Implementation Plan

# st-f4a6 plan: compare FIRMS with DEA Hotspots weekly

All pointers in the story were verified in the worktree (branch story/st-f4a6, HEAD e65076f). No prerequisite is missing. Build agents leave everything uncommitted; the orchestrator commits.

## Verified facts that shape the plan

- `src/fire_exposure/http.py` has `fetch(url, opener=..., sleep=..., attempts=5, timeout=60)` calling `opener(url, timeout=...)`; raises `FetchError`. It cannot set headers, so `sources/dea.py` supplies its own default opener that wraps `urllib.request.urlopen(Request(url, headers={"User-Agent": generic}))`. Tests inject a fake opener.
- `core.hotspot.satellite` holds the raw FIRMS code (`N20` in `tests/fixtures/firms/viirs_noaa20_nrt.csv`), but `core.hotspot.sensor` (`VIIRS_NOAA20`, `VIIRS_NOAA21`) is the reliable key (areas.toml, `exposure_helpers.add_hotspot` writes satellite `'N'`). The plan maps by `sensor`: `VIIRS_NOAA20` to DEA `NOAA 20`, `VIIRS_NOAA21` to DEA `NOAA 21` (equivalent to the FIRMS `N20`/`N21` mapping in the design). `VIIRS_SNPP` and `MODIS` are not compared.
- `checks.load_checks()` reads only the top-level `checks` table of `checks.toml`, so a `[verify.dea]` table is ignored by it (a test will prove it still loads).
- `checks.EXIT_ADVISORY` is 4. `meta.run.kind` allows `'verify'`. Migration numbering: new file `3001_verify.sql` (existing max is 3801; ordering is by number so 3001 sorts before 3801, fine for a fresh database; the runner is forward-only and applies by version, confirm in `db.migrate` that a lower number than the latest applied is accepted on a test database that has run the other migrations; tests use fresh databases so this only matters in production, where 3001 is simply unapplied and gets applied).
- `tests/test_orchestration.py` and `tests/test_orchestration_checks.py` do not assert job or schedule counts, so no extension of the touches list is expected. If a pre-existing test fails because Definitions gained a job and schedule, make the smallest fix and name it in the report.
- Orchestration tests scan `src/fire_exposure/orchestration/` for uppercase SELECT, INSERT, DELETE (comments and docstrings included). All SQL goes to `verify.py`.
- The archived module `~/Documents/ZZ. Archive/Bushfire/src/bushfire/io/dea_hotspots.py` is at git sha `a2ae14f`; provenance comment: `# Adapted from Bushfire/src/bushfire/io/dea_hotspots.py at a2ae14f`. Its `sortBy=id` (needed for paging under a CQL filter), `getfeature_url` parameters and GeoJSON point parsing are the pattern.

## Decisions stated up front

- Window: half-open `[window_start, window_end)` in UTC dates, 7 days; `window_end` is the most recent Monday on or before the run date, `window_start = window_end - 7 days`.
- One `meta.verify` row per (window, sensor), so each sensor has its own match rate. One DEA fetch per window covers both satellites. A fetch failure writes one `missed` row per sensor (counts and rate NULL).
- Newest row wins: `meta.verify` has a `verify_id bigint generated always as identity` and a view `meta.verify_latest` (DISTINCT ON window_start, window_end, sensor ORDER BY verify_id DESC). The table is never updated or deleted.
- Re-check: windows whose newest row for any sensor is `missed`, with `window_start` between `current_start - 8 weeks` and `current_start - 7 days` inclusive, are re-run oldest first, then the current window. Re-running the current window again simply appends rows.
- Counts: `firms_count` = FIRMS rows for the sensor with `acquired_at` in the window; `dea_count` = DEA detections for that satellite in the window (the fetch pads the datetime filter by 30 minutes each side so edge detections can still find partners; padding rows are not counted); `matched` = FIRMS rows with at least one DEA detection from the same satellite within 1000 m (`ST_DWithin` on EPSG:9473, ADR 0003) and within 30 minutes (inclusive) on `acquired_at`; `match_rate = matched / firms_count`.
- Outcome: `pass` when `match_rate >= min_match_rate` (0.9, `[verify.dea] min_match_rate` in `checks.toml`), else `advisory`. When `firms_count = 0`: rate NULL, outcome `pass` if `dea_count = 0` else `advisory`.
- Exit code: the CLI exits `checks.EXIT_ADVISORY` (4) if any row written in that run is `advisory` or `missed`, else 0; 1 on database/config errors; 2 on usage errors. Dagster: the weekly op succeeds in those cases (logs a warning and returns outcome metadata); it fails only on unexpected errors (the existing failure alert covers it).
- DEA detections reach SQL through a per-run temp table (`COPY` of lon, lat, satellite, acquired_at; geom built with `ST_Transform(ST_SetSRID(ST_MakePoint(lon, lat), 4326), 9473)`; gist index; `ANALYZE`), created inside `conn.transaction()` with `ON COMMIT DROP` because `db.connect` is autocommit.

## Steps

1. `src/fire_exposure/sources/dea.py` (no DB): constants, `build_cql`, page URL builder, `fetch_pages` with injected opener, `parse_page`, errors. Fixtures `tests/fixtures/dea/*.json`. Tests in `tests/test_dea_verify.py` (non-db): CQL contains `'EPSG:4326'` and `product = 'AFIMG'` and the satellite list; two-page fake WFS is read to the end (page 1 full, page 2 short), with `startIndex` advancing and `sortBy=id`; a bad body (XML exception report, non-JSON, feature without Point or datetime) raises `DeaResponseError`; `FetchError` passes through as `DeaFetchError`/`FetchError`; User-Agent has no personal detail.
2. `src/fire_exposure/sql/migrations/3001_verify.sql`, `[verify.dea]` in `src/fire_exposure/checks.toml`, `src/fire_exposure/verify.py` (windows, config loader, landing, temp table, matching SQL, append rows, re-check, `run_verify`). db tests (marked `@pytest.mark.db`) in `tests/test_dea_verify.py`: hand-computed matched count and rate; 1.2 km and 31 minute pairs do not match while 800 m / 30 minutes do; fetch failure writes `missed` rows; missed last week plus a working fake WFS writes a new row for that window and the current one (and `meta.verify_latest` shows the new outcome); append-only; checks.toml still loads with `load_checks()` and the threshold reads as 0.9; unreadable or out-of-range threshold raises.
3. `src/fire_exposure/cli/verify_dea.py` (`register(app)`, command `verify-dea`, `--date`, `--dsn`, module-level `OPENER` and `NOW` hooks) and Dagster pieces in `src/fire_exposure/orchestration/steps.py` (`verify_dea` step) and `definitions.py` (op `verify_dea`, `verify_dea_job`, schedule `verify_dea_weekly`, cron `13 3 * * 1`, UTC, STOPPED, run date from tick). Tests: CLI exit code 4 on a fetch failure (db), exit 0 on a pass (db), usage error without a DSN; schedule metadata and three fire times via `dagster._utils.schedules.cron_string_iterator` all on Mondays at 03:13 UTC; job resolves from `definitions.defs`; one db test drives the step with a fake opener; orchestration SQL-word scan still clean.
4. `data/SOURCES.md` DEA row, `docs/walkthroughs/30-dea-verify.md`, full gates.

## What each test proves

- CQL/paging tests: the URL carries the trailing CRS (without it the real service returned 0 rows) and the AFIMG filter, and the client does not stop after one page.
- Matching tests: the SQL distance and time bounds are exactly 1 km and 30 minutes, same satellite only, and the counts equal hand-computed constants in the test comments.
- Missed/recheck tests: a failed fetch is recorded, not skipped; a later run re-checks it; history is append-only and the newest row wins.
- Schedule test: Monday 03:13 UTC.

## Gates

`uv run pytest -q` (Colima running, `scripts/db-up` run), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` prints nothing apart from the known pre-existing `stories/st-445e-*.md` line 54 hit, which agents ignore. Also run `git status` and confirm only the touches list (plus any named small extension) changed.

## Implementation Notes

- 2026-11-21T16:55:50.926Z: Built via kit:build-flow in 4 serial batches (DEA client; meta.verify migration and matching; verify-dea CLI and Dagster job and schedule; SOURCES row, walkthrough 30 and gates), all reviewed clean. Final verification: 862 passed, 3 deselected; ruff check, ruff format --check and mypy clean. Commit ab49014. DEA licence CC BY 4.0 and the Geoscience Australia copyright notice were checked against the DEA Hotspots product page on 2026-11-22. One plan deviation: the USER_AGENT test asserts no '@' only, because the identity scan covers home-path strings. Schedule verify_dea_weekly ships STOPPED; turning it on belongs with the luminosity schedule work.

## Questions
