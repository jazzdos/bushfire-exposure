# 30 DEA verify

## What changed

A weekly check compares the FIRMS VIIRS detections for NOAA 20 and NOAA 21 in `core.hotspot` with the detections that Digital Earth Australia (DEA) publishes for the same satellites. DEA needs no key.

New files:

- `src/fire_exposure/sources/dea.py` is the DEA Hotspots WFS client. It builds the CQL filter (bounding box, datetime window, product `AFIMG`, satellite `NOAA 20` or `NOAA 21`), pages through `https://hotspots.dea.ga.gov.au/geoserver/public/wfs` for layer `public:hotspots` with `count` and `startIndex`, and parses the GeoJSON into `Detection` values. It holds no SQL. A bad body raises `DeaResponseError`, and a query that needs more than 500 pages raises `DeaPageLimitError`. GET retries come from `fire_exposure.http.fetch`.
- `src/fire_exposure/verify.py` holds the windows, the matching SQL and `run_verify`. All SQL for the feature is in this module.
- `src/fire_exposure/sql/migrations/3001_verify.sql` creates the append only table `meta.verify` and the view `meta.verify_latest`.
- `src/fire_exposure/cli/verify_dea.py` adds `fire-exposure verify-dea` with `--date` and `--dsn`.
- `tests/test_dea_verify.py` tests the client, the matching, the missed and re-check paths, the CLI, the Dagster job and schedule.
- `tests/fixtures/dea/` holds hand-written WFS responses (see its README). No test opens a network socket; DEA responses come from fake openers.
- `docs/walkthroughs/30-dea-verify.md` is this note.

Changed files:

- `src/fire_exposure/checks.toml` gains a `[verify.dea]` table with `min_match_rate = 0.9`.
- `src/fire_exposure/orchestration/steps.py` gains `verify_dea`, which opens a connection and calls `verify.run_verify`.
- `src/fire_exposure/orchestration/definitions.py` gains the op `verify_dea`, the job `verify_dea_job` and the schedule `verify_dea_weekly`.
- `data/SOURCES.md` gains a `dea_hotspots` row.

Behaviour:

- The window is half open, `[start, end)`, seven UTC days long, and ends on the most recent Monday on or before the run date. A run on a Monday checks the week that ended that morning.
- Each run writes one `meta.verify` row per window and sensor (`VIIRS_NOAA20`, `VIIRS_NOAA21`). One DEA fetch per window covers both satellites. The fetch window is padded by 30 minutes at each end so that detections near the window edges can still find a partner.
- A FIRMS detection is matched when a DEA detection from the same satellite lies within 1000 m in EPSG:9473 and within 30 minutes (inclusive). `match_rate` is matched divided by `firms_count`. The row is `pass` at 0.9 or more and `advisory` below. With no FIRMS detections the rate is NULL and the row is `pass` when DEA also has none, `advisory` otherwise.
- When the fetch fails (`DeaError` or `FetchError`) the run writes `missed` rows for that window, with the four figures NULL, and carries on. Every run also re-checks each window whose newest row is `missed`, when the window started within the previous eight weeks.
- `meta.verify` is append only. A re-check adds rows and the newest row for a window and sensor wins. The view `meta.verify_latest` returns those rows.
- The raw DEA pages are landed under the dataset name `dea_hotspots` and each is recorded in `meta.fetch_log`. The run is recorded in `meta.run` with kind `verify`.
- The CLI prints a table of the rows written and a summary line. It exits 0 when every row passes, 4 (`checks.EXIT_ADVISORY`) when any row written is `advisory` or `missed`, 1 on a database or config error and 2 on a usage error.
- The Dagster job `verify_dea_job` succeeds on `advisory` or `missed` rows. It logs a warning for each and attaches the outcomes as output metadata. Only an unexpected error fails the run and so raises the failure alert.
- The schedule `verify_dea_weekly` uses cron `13 3 * * 1` in UTC (Monday 03:13) and ships stopped.

## Why

- One row per window and sensor, not one combined row per window. The two satellites can differ, and a combined rate would hide a single sensor with poor agreement. Per-sensor rows also let one sensor pass while the other is flagged.
- The matching runs in SQL on projected geometry, not in Python. The DEA detections are loaded into a temporary table with a generated EPSG:9473 geometry and a GiST index, and `ST_DWithin` joins them to `core.hotspot.geom`. This uses the index and keeps the distance definition the same as the exposure queries.
- The threshold lives in its own `[verify.dea]` table. Entries under `[checks.*]` require a SQL file and reject unknown keys, and this is a verification threshold, not a data check.
- The trailing `'EPSG:4326'` in the `BBOX(geometry,w,s,e,n,'EPSG:4326')` CQL is required. Without it the same query returned 0 rows on 2026-11-20.
- `AFIMG` is the DEA product that corresponds to the FIRMS VIIRS 375 m product. DEA also serves other products (for example MODIS and Himawari), which are not comparable to FIRMS VIIRS and are not requested.
- A week that cannot be fetched is recorded as `missed`, not skipped. On 2026-11-20 DEA served detections from June 2025 only, so older windows cannot be fetched. A silent skip would look like a pass. A `missed` row keeps the gap visible and is retried for eight weeks.
- The pass rate is 0.9. FIRMS and DEA process the same VIIRS granules by different pipelines, so some detections will not pair up. The value is a starting point that flags a clear drop and is set in `checks.toml` so it can change without code.
- The outcome is advisory, not blocking. A low match rate is a prompt to look at the source, and the exposure numbers for the week are not withheld.
- The schedule ships stopped, like the other schedules. A later story turns schedules on, on luminosity.
- The licence in `data/SOURCES.md` is CC BY 4.0, confirmed on 2026-11-22 from the DEA Hotspots product page (knowledge.dea.ga.gov.au/data/product/dea-hotspots), with the notice "© Commonwealth of Australia (Geoscience Australia)".

## How to check

Run from the repository root with Colima running and `scripts/db-up` done.

```text
uv run pytest -q tests/test_dea_verify.py
```

Expected: all tests pass. They cover the CQL and URL, paging, parsing errors, the matching radius and time edges, the pass and advisory split, the `missed` rows and their re-check, the append only behaviour, the CLI exit codes, and the Dagster job and schedule (cron, UTC, stopped).

```text
uv run fire-exposure verify-dea --help
```

Expected: usage text for `verify-dea` with the `--date` and `--dsn` options.

```text
export FIRE_EXPOSURE_DSN=<dsn of the local database>
uv run fire-exposure verify-dea --date 2026-11-16
```

Expected: needs network access to DEA and the database named by `FIRE_EXPOSURE_DSN`. No key is used. It prints a table with a header (`window_start window_end sensor firms dea matched rate outcome`) and two rows for the window 2026-11-09 to 2026-11-16, then a line such as `verify-dea 2026-11-16: 2 pass, 0 advisory, 0 missed`. The exit code is 0, or 4 when any row is `advisory` or `missed`. Windows already `missed` in the previous eight weeks are listed first. With an empty `core.hotspot` the FIRMS count is 0, so the rows are `pass` only if DEA also returned none.

```text
psql "$FIRE_EXPOSURE_DSN" -c "SELECT window_start, sensor, firms_count, dea_count, matched, match_rate, outcome FROM meta.verify_latest ORDER BY window_start, sensor"
```

Expected: one row per window and sensor, showing the newest outcome.

```text
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Expected: the tests and lint pass, and the identity scan prints nothing from this story's files.

## Likely questions

- Why 0.9? FIRMS and DEA run separate pipelines over the same VIIRS passes, so full agreement is not expected. 0.9 is a threshold that should be exceeded when both are healthy and missed when one drops detections. It sits in `[verify.dea]` in `checks.toml` so it can be tuned from the first real weeks of data without a code change.
- Why AFIMG? It is the DEA VIIRS 375 m product, which is the resolution of the FIRMS VIIRS data in `core.hotspot`. The other DEA products are different sensors or resolutions.
- Why per-sensor rows? NOAA 20 and NOAA 21 are checked separately because a fault in one would be diluted in a combined rate. The cost is two rows per window.
- What happens when DEA is down? The GET is retried by `fire_exposure.http.fetch`. If it still fails, or the body is not valid, the run writes `missed` rows for that window and carries on with the others. The run itself is not failed.
- What does a `missed` row mean and how is it retried? It means the comparison could not run, so its four figures are NULL. Each later run re-checks every window whose newest row is `missed` and that started within the previous eight weeks. When a re-check succeeds, the new row wins in `meta.verify_latest` and the `missed` row stays in `meta.verify` as history. After eight weeks the window is no longer retried.
- Why is the schedule stopped? All schedules ship stopped. Turning them on is part of the deployment on luminosity.
- Why can the CLI exit with 4 when the Dagster run succeeded? Exit 4 is the repository's advisory code, also used by `check`, so an operator at a terminal sees that something needs a look. Dagster treats an advisory result as a successful run with a warning, so the failure alert is kept for real errors.
- How are DEA and FIRMS timestamps compared? Both sides are timezone-aware UTC. The DEA `datetime` property is parsed to UTC, and a value with no zone is read as UTC. `core.hotspot.acquired_at` is a `timestamptz`. A pair matches when the times differ by at most 30 minutes.
- Why EPSG:9473 for the 1 km distance? ADR 0003 stores and joins everything in EPSG:9473, a metric CRS for Australia. The DEA longitude and latitude are transformed to it on load, so the 1000 m radius is measured the same way as the exposure distances. The scale error is about 1.4% at worst in WA, which is small against a 1 km radius and a 375 m pixel.
- Why not match in Python? The matching is a spatial join over thousands of points a week. PostGIS with a GiST index does it in one query, and the same SQL is easy to inspect and test.
- Why are windows half open? Consecutive windows then share no day, so a detection is counted in exactly one window. The migration enforces `window_end = window_start + 7`.
