---
id: st-f743
title: Add fetch and load CLI commands with run records
type: feature
epic: st-dde4
priority: P1
depends_on: [st-c36a, st-7f84, st-c3de]
touches: [docs/walkthroughs/11-hotspots-cli.md, src/fire_exposure/cli/hotspots.py, src/fire_exposure/runlog.py, src/fire_exposure/sql/migrations/1101_run.sql, tests/test_cli_hotspots.py, tests/test_runlog.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Wires S08, S09 and S10 into the M1 deliverable.

- Migration: `meta.run` (run_id uuid, kind daily/backfill/verify/manual, partition_date, status running/succeeded/failed/abandoned, failed_step, started_at, finished_at, counts jsonb, git_sha, uv_lock_sha256, postgis_version, proj_version). The last two come from `postgis_full_version()` and `postgis_proj_version()` at run start, so the 4326 to 9473 transformation in use is on record (design section 6).
- `src/fire_exposure/runlog.py`: start, a step context manager that records the failing step name (pattern: `~/Documents/accu-tracker/src/accu_tracker/monthly.py`), finish, fail, and `mark_abandoned` for `running` rows older than 6 hours, called when each run starts (pattern: swan-wetland-change crash recovery).
- CLI module `cli/hotspots.py`: `fire-exposure fetch --date YYYY-MM-DD [--sensor ...] [--area wa]` lands raw bodies and logs fetches; `fire-exposure load --date YYYY-MM-DD [--allow-empty]` parses landed bodies and calls `replace_slice`; `fire-exposure hotspots --date ...` does both.
- Landing names: dataset `firms_<source lower-case>`, `as_of` the fetch time in UTC (`YYYYMMDDTHHMMSSZ`), name `<source>_<utc date>.csv`. The 5-day re-pull fetches each date up to five times with different bytes as late rows arrive, so every fetch lands as a new file and none conflicts; this also keeps every NRT version, which design section 7 treats as irreplaceable. `load` reads, per (sensor, date), the body of the newest `meta.fetch_log` row.
- A sensor-day that `route` (S09) marks unavailable is not requested and gets no slice row; the run records it under `counts.unavailable.<sensor>` in `meta.run` and still succeeds. Reads `FIRMS_MAP_KEY` and `FIRE_EXPOSURE_DSN`. Logs to `<log root>/fire-exposure.log` with `SecretFilter` set for the key.
- The HTTP opener is injectable so CLI tests run offline.

## Acceptance Criteria

- [ ] A CliRunner test with a fake opener serving the S06 NRT fixture runs `hotspots --date <the fixture's acq_date>` and leaves the README row count in `core.hotspot` and a `succeeded` run row (db test).
- [ ] Two fetches of one date whose fake bodies differ both land without error, and `load` then loads the second body (db test).
- [ ] With a fake availability that covers no source for NOAA-21 on the date, no NOAA-21 request is made, no NOAA-21 slice row exists, and `counts` records it as unavailable (db test).
- [ ] A failure injected while loading leaves `status = 'failed'` and a `failed_step` naming the step and sensor (db test).
- [ ] A `running` row older than 6 hours becomes `abandoned` when the next run starts (db test).
- [ ] The run row records the git SHA and the sha256 of `uv.lock`, read first from `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` (set in the image by S23 and S24b, which has no `.git`), else from the working tree; a test sets both variables and checks the row.
- [ ] After a test run, the log file does not contain the test key.
- [ ] The run row's `proj_version` equals `SELECT postgis_proj_version()` on the test server (db test).
- [ ] `uv run fire-exposure hotspots --help` lists `--date` and `--allow-empty`.
- [ ] `docs/walkthroughs/11-hotspots-cli.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified against the worktree (st-f743)

Prerequisites S08, S09, S10 and the S06 parser are all merged. What exists:
- `src/fire_exposure/landing.py`: `store_raw(dataset, as_of, name, data, paths=)`, `record_fetch(conn, url=, landed=, fetched_at=, run_id=)` (run_id is TEXT in `meta.fetch_log`), `format_as_of`.
- `src/fire_exposure/http.py`: `SecretFilter`, `redact`, `fetch`.
- `src/fire_exposure/sources/firms.py`: `load_areas`, `sensors_for`, `availability(key, opener, cache_dir)`, `route(sensor, day, availability)`, `fetch_source_day(key, source, day, bbox, opener)` returning `FirmsBody(body, source, product, url_redacted, transactions)`. There is no `fetch_day`-level unavailable handling needed in the CLI: call `route` first, and skip when it returns None so no request is made.
- `src/fire_exposure/load/hotspots.py`: `replace_slice(conn, sensor, utc_date, SliceMeta, rows, allow_empty=)`, `SliceMeta(product, source, version, sha256, run_id)`, `HotspotLoadError`. `core.hotspot_slice.run_id` is TEXT.
- `src/fire_exposure/sources/firms_parse.py`: `parse_hotspots(source, text)`, `SOURCES`.
- `src/fire_exposure/config.py`: `Paths.from_env()` (`raw`, `interim`, `log_root`); `FIRE_EXPOSURE_DATA_ROOT` and `FIRE_EXPOSURE_LOG_ROOT` env vars.
- `src/fire_exposure/cli/__init__.py` auto-discovers `cli/*.py` exposing `register(app)`. Sibling patterns: `cli/ref_fetch_osm.py` (module-level opener hooks, `--dsn` with envvar `FIRE_EXPOSURE_DSN`), `cli/ref_load_osm.py`.
- Latest migration is `3801_hotspot_brightness.sql`; story 11 uses `1101_run.sql` (applies between 1001 and 1301 by version order).
- Test fixtures: `tests/fixtures/firms/viirs_noaa20_nrt.csv` (20 data rows, acq_date 2026-11-18, source VIIRS_NOAA20_NRT, 14-column NRT header), `data_availability.csv` (synthetic). `tests/test_firms_client.py` has `FakeResponse`/`FakeOpener` style fakes (opener called as `opener(url, timeout=...)`, returns a context manager with `.read()`).
- `scripts/db-up` exists; db tests need Colima and PostGIS up. `uv.lock` is at the repo root. `areas.toml` sensors for wa: VIIRS_SNPP (until 2026-11-02), VIIRS_NOAA20, VIIRS_NOAA21, MODIS.
- No existing git-sha, uv.lock hash or log-file code. `meta.run` does not exist.

Nothing contradicts the story, so it is implementable as specified.

## Design decisions the implementer must follow

- One run per CLI invocation, kind `manual`. `hotspots` does fetch then load under one run.
- Sensor-day steps are named `fetch:<sensor>` and `load:<sensor>`, so `failed_step` names step and sensor (for example `load:VIIRS_NOAA20`).
- Unavailable sensor-day: recorded as `counts.unavailable.<sensor> = ["YYYY-MM-DD"]` (a list of ISO dates). No request, no landed file, no fetch_log row, no slice row. The run still succeeds.
- `counts` layout: `{"unavailable": {...}, "fetched": {sensor: {"source", "sha256", "bytes"}}, "loaded": {sensor: {"action", "row_count", "duplicates_collapsed"}}}`.
- Hooks for tests, module level in `cli/hotspots.py`: `OPENER: Callable[..., Any] | None = None` (serves both the availability CSV and the area CSV; None means real urlopen) and `NOW: Callable[[], datetime] = lambda: datetime.now(UTC)`. Tests replace `NOW` so two fetches in one second land under different `as_of` stamps (a same-second, different-bytes fetch would otherwise raise LandingConflictError).
- Landing: dataset `firms_<source lower>` (for example `firms_viirs_noaa20_nrt`), `as_of = NOW()`, name `<source>_<YYYY-MM-DD>.csv`, then `record_fetch(..., fetched_at=NOW(), run_id=str(run.run_id))`. `url` passed to `record_fetch` is `FirmsBody.url_redacted` (redacting twice is harmless).
- `load` per (sensor, date): query `meta.fetch_log` for rows whose dataset is `firms_<sensor lower>_sp` or `_nrt` and where `right(path, len(name)) = name` for the matching `<source>_<date>.csv`; take the newest by `as_of DESC, fetched_at DESC, id DESC`. Read the file under `Paths.data_root / path`, check its sha256 equals the row's sha256 (error if not), then `parse_hotspots(source, text)` and `replace_slice`. `SliceMeta`: product from the source suffix, source, sha256 from the row, `version` = sorted distinct row versions joined by "," (use `"none"` for an empty body), `run_id=str(run_id)`.
- Standalone `load` for a sensor with no fetch_log row fails that step (`load:<sensor>`) with a clear message. Under `hotspots`, sensors recorded unavailable are skipped in load.
- Logging: a context manager adds a `FileHandler` at `<log_root>/fire-exposure.log` (mkdir parents) to the `fire_exposure` logger at INFO with `SecretFilter([key])` on the handler, and removes and closes it on exit so repeated CliRunner calls do not leak handlers. Error text echoed to stderr is also scrubbed of the key.
- Env: `FIRMS_MAP_KEY` (required for `fetch` and `hotspots`, exit 2 if unset, never a CLI option), DSN via `--dsn` with envvar `FIRE_EXPOSURE_DSN` (exit 2 if unset). Validate inputs (date format, area, `--sensor` names in the area) before starting a run. Exit codes: 0 ok, 1 run failure, 2 usage or config.
- Git SHA and uv.lock hash: env `FIRE_EXPOSURE_GIT_SHA` / `FIRE_EXPOSURE_UV_LOCK_SHA256` first, else `git rev-parse HEAD` and sha256 of `uv.lock` found from the repo root (`Path(__file__).resolve().parents[2]`), else NULL. Never write an absolute path into a tracked file (the identity scan checks).

## Steps

### Batch 1 (foundation)
1. `src/fire_exposure/sql/migrations/1101_run.sql`: create `meta.run` (run_id uuid PK, kind CHECK in daily/backfill/verify/manual, partition_date date, status CHECK in running/succeeded/failed/abandoned default running, failed_step text, started_at timestamptz default now(), finished_at, counts jsonb NOT NULL default '{}', git_sha, uv_lock_sha256, postgis_version, proj_version) plus an index on (status, started_at).
2. `src/fire_exposure/runlog.py`: `Run` dataclass (run_id str, counts dict, failed_step); `git_sha`, `uv_lock_sha256` helpers; `mark_abandoned(conn, hours=6)`; `start(conn, kind, partition_date, environ=None)` which calls `mark_abandoned` first, then inserts with `postgis_full_version()` and `postgis_proj_version()`; `step(run, name)` context manager that sets `run.failed_step` (innermost name wins) and re-raises; `finish(conn, run)`; `fail(conn, run)`.
3. `tests/test_runlog.py` (db-marked where needed). Each test proves:
   - table and checks exist, bad kind or status rejected;
   - `start` writes a `running` row with `proj_version` equal to `SELECT postgis_proj_version()` and `postgis_version` equal to `postgis_full_version()`;
   - both env vars set, row has those exact values; env unset, `git_sha` is 40 hex and the hash equals sha256 of the repo `uv.lock`;
   - `step` records the failing step name and re-raises, nested step keeps the innermost name;
   - `finish` sets succeeded, finished_at and counts; `fail` sets failed, failed_step, finished_at;
   - a `running` row with started_at 7 hours old becomes `abandoned` (with finished_at) on the next `start`, a 1-hour-old row and a finished row are untouched.

### Batch 2 (CLI and docs)
4. `src/fire_exposure/cli/hotspots.py` with `register(app)` adding top-level commands `fetch`, `load`, `hotspots` as described above. `fetch` options: `--date`, `--sensor` (repeatable, default `sensors_for(area, day)`), `--area` (default wa), `--dsn`. `load`: `--date`, `--sensor`, `--area`, `--allow-empty`, `--dsn`. `hotspots`: all of them.
5. `tests/test_cli_hotspots.py` (db tests use `db_dsn`, set `FIRE_EXPOSURE_DATA_ROOT` and `FIRE_EXPOSURE_LOG_ROOT` to tmp_path, `FIRMS_MAP_KEY` to a fake key, `FIRE_EXPOSURE_DSN`, monkeypatch `hotspots.OPENER` and `hotspots.NOW`). Each test proves one acceptance criterion:
   - hotspots on 2026-11-18 with `--sensor VIIRS_NOAA20` and a fake opener serving a synthetic availability CSV plus the S06 NRT fixture leaves 20 rows in `core.hotspot`, one slice row, a `succeeded` run row, a landed file at `raw/firms_viirs_noaa20_nrt/<as_of>/VIIRS_NOAA20_NRT_2026-11-18.csv`, and a fetch_log row with the redacted URL and run_id.
   - Two `fetch` calls with different bodies (second drops a row) at different NOW values both land (two files, two fetch_log rows, no error); `load` then loads the second body (slice sha256 equals the second body's, row count is 19).
   - Availability covers NOAA20 but not NOAA21; run with both sensors: the opener recorded no NOAA21 area URL, no NOAA21 slice row, `counts->'unavailable'->'VIIRS_NOAA21'` is `["2026-11-18"]`, status `succeeded`.
   - Monkeypatching `fire_exposure.cli.hotspots.replace_slice` to raise leaves exit code 1, status `failed`, `failed_step = 'load:VIIRS_NOAA20'`.
   - A pre-inserted `running` row 7 hours old is `abandoned` after a CLI run.
   - Env `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` set: run row carries them.
   - After a run the log file exists, is non-empty (contains a redacted `GET` line) and does not contain the fake key; also no key in CLI output.
   - Run row `proj_version` equals `SELECT postgis_proj_version()`.
   - Non-db tests: `hotspots --help` lists `--date` and `--allow-empty`; `fetch --help` lists `--sensor`; missing `FIRMS_MAP_KEY` exits 2; bad date exits 2; unknown sensor exits 2; an empty body over a non-empty slice fails without `--allow-empty` and succeeds with it.
6. `docs/walkthroughs/11-hotspots-cli.md` with H2 sections What changed, Why, How to check, Likely questions (format in `docs/walkthroughs/README.md`; see `10-slice-replace.md` for style).
7. Gates: `scripts/db-up`, `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (prints nothing), `uv run fire-exposure hotspots --help`.

## Implementation Notes

## Questions
