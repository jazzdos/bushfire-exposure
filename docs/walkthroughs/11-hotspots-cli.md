# 11 Hotspots CLI

## What changed

- `src/fire_exposure/sql/migrations/1101_run.sql` creates `meta.run`, the run log. One row per pipeline run.
  - Columns: `run_id` (uuid, primary key), `kind` (`daily`, `backfill`, `verify` or `manual`), `partition_date` (date, nullable), `status` (`running`, `succeeded`, `failed` or `abandoned`, default `running`), `failed_step`, `started_at` (timestamptz, default `now()`), `finished_at`, `counts` (jsonb, default `{}`), `git_sha`, `uv_lock_sha256`, `postgis_version` and `proj_version`.
  - `kind` and `status` have check constraints, and `run_status_started_at_idx` indexes `(status, started_at)` for the abandon sweep.
  - `meta.fetch_log.run_id` and `core.hotspot_slice.run_id` are text columns that hold `str(run_id)`. They are not foreign keys to this table.
  - The number 1101 follows the story numbering (this is story 11), as 1001 did for story 10.
- `src/fire_exposure/runlog.py` is the run log API. All of it takes an autocommit connection from `connect()`.
  - `Run` is a dataclass with `run_id` (a string), `counts` (a dict) and `failed_step`.
  - `start(conn, kind, partition_date, environ=None)` first calls `mark_abandoned`, then inserts a `running` row. `postgis_version` and `proj_version` come from `postgis_full_version()` and `postgis_proj_version()` in the insert, so they are the server's own values.
  - `step(run, name)` is a context manager. If its body raises, it sets `run.failed_step` to `name` (only when none is set yet, so the innermost step wins) and re-raises the same exception.
  - `finish(conn, run)` sets `succeeded`, `finished_at` and `counts`.
  - `fail(conn, run)` sets `failed`, `failed_step`, `finished_at` and the partial `counts`.
  - `mark_abandoned(conn, hours=6)` sets `abandoned` and `finished_at` on every row still `running` that started more than 6 hours ago, and returns the count.
  - `git_sha()` and `uv_lock_sha256()` read `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` when set and non-empty. Otherwise they run `git rev-parse HEAD` in the repo root and hash `uv.lock`, and return None if neither works. The image build sets the two env vars in S23 and S24b, because a container has no `.git` directory and may not ship `uv.lock` at the same path.
- `src/fire_exposure/cli/hotspots.py` adds three commands through `register(app)`. `cli/__init__.py` discovers the module, so no other file changes.
  - `fire-exposure fetch --date YYYY-MM-DD [--sensor S]... [--area wa] [--dsn DSN]`.
  - `fire-exposure load --date YYYY-MM-DD [--sensor S]... [--area wa] [--allow-empty] [--dsn DSN]`.
  - `fire-exposure hotspots` takes the same options as `load` and runs fetch then load under one run.
  - `--sensor` is repeatable and defaults to the area's sensors for that day (`firms.sensors_for`). `--area` defaults to `wa`. `--dsn` defaults to `FIRE_EXPOSURE_DSN`.
  - `fetch` and `hotspots` need `FIRMS_MAP_KEY`. `load` does not read it.
  - Every input is checked before a run starts: a bad date, an unknown area, an unknown sensor, a missing DSN or a missing key (when needed) exits 2 with a message and writes no `meta.run` row.
  - Every command records one `meta.run` row, with kind `manual` and `partition_date` set to the requested day.
- Fetch behaviour, per sensor, inside `runlog.step(run, "fetch:<sensor>")`:
  1. Read `data_availability` once per invocation, cached under the interim tree.
  2. Route the sensor to a source for the day (SP first, then NRT).
  3. If no source covers the day, the sensor-day is recorded under `counts.unavailable.<sensor>` as a list of dates. No area request is made, and no slice row is written.
  4. Otherwise fetch the body and land it with `landing.store_raw`: dataset `firms_<source lower>` (for example `firms_viirs_noaa20_nrt`), `as_of` the UTC fetch time from the `NOW` hook (rendered like `20261120T010000Z`), and name `<source>_<utc date>.csv`.
  5. Write a `meta.fetch_log` row with the redacted URL, the landed path, the sha256, the size, the fetch time and the run id.
  6. Add `counts.fetched.<sensor>` with the source, sha256 and byte count.
- Every fetch lands as a new file under a new `as_of` directory, even when the bytes match an earlier fetch. Nothing is overwritten.
- Load behaviour, per sensor, inside `runlog.step(run, "load:<sensor>")`:
  1. Skip sensors recorded as unavailable earlier in the same run.
  2. Pick the newest `meta.fetch_log` row for the sensor-day. The lookup matches the `firms_<sensor>_sp` and `firms_<sensor>_nrt` datasets whose path ends with `/<source>_<date>.csv`, ordered by `as_of`, then `fetched_at`, then `id`, newest first. No row raises `HotspotCommandError` ("run `fetch` first").
  3. Read the landed file, confirm its sha256 equals the logged one, and refuse a path outside the data root.
  4. Parse it with `parse_hotspots`, build a `SliceMeta` (product from the source name, version from the distinct row versions or `none` for an empty body, sha256, run id), and call `replace_slice`.
  5. Add `counts.loaded.<sensor>` with the action, row count and duplicates collapsed.
- Run handling in `_execute`: start the run, open the log file, run the steps, then `finish`. Any exception is caught, `fail` records the run, the message is written to stderr and the command exits 1.
- Logging: records from the `fire_exposure` logger go to `<log root>/fire-exposure.log` through a file handler with `SecretFilter` (from S07) installed, set up with the key as the secret. The log root comes from `FIRE_EXPOSURE_LOG_ROOT`, the data root from `FIRE_EXPOSURE_DATA_ROOT`.
- Test hooks: the module attributes `OPENER` (None means real urllib) and `NOW` (a callable returning an aware datetime) are replaced by tests, so no test opens a socket and file names are deterministic.
- `tests/test_runlog.py` has 18 tests and `tests/test_cli_hotspots.py` has 19, 37 in total. Each acceptance criterion maps to these:
  - A run row is written with status, step, counts and finish time: `test_start_writes_running_row_with_server_versions`, `test_finish_sets_succeeded_finished_at_and_counts`, `test_fail_sets_failed_step_and_keeps_partial_counts` and `test_table_exists_and_checks_reject_bad_values`.
  - The failing step is recorded and the exception passes through unchanged: `test_step_records_failing_step_and_reraises_same_exception`, `test_nested_step_keeps_innermost_name`, `test_clean_step_leaves_failed_step_none` and, through the CLI, `test_load_failure_marks_run_failed_at_the_load_step`.
  - A run left `running` for over 6 hours becomes `abandoned` on the next start, and only that run: `test_start_abandons_only_stale_running_rows`, `test_mark_abandoned_returns_count` and `test_stale_running_run_is_abandoned`.
  - Git sha and uv.lock sha256 are recorded, from the env vars first: `test_git_sha_env_wins`, `test_git_sha_empty_env_falls_back_to_git`, `test_git_sha_falls_back_to_git`, `test_git_sha_none_when_git_fails`, `test_uv_lock_sha256_env_wins`, `test_uv_lock_sha256_from_file`, `test_uv_lock_sha256_none_when_missing`, `test_start_records_env_values`, `test_start_records_git_and_lock_when_env_unset` and `test_run_row_carries_code_environment`.
  - PostGIS and PROJ versions are on the run row: `test_start_writes_running_row_with_server_versions` and `test_run_row_records_proj_version`.
  - `hotspots` fetches, lands, logs and loads, with the file named `<source>_<date>.csv` in a `<as_of>` directory, a sidecar checksum and a redacted URL in the fetch log: `test_hotspots_fetches_lands_logs_and_loads`.
  - A second fetch with new bytes lands a second file, and `load` uses the newest: `test_refetch_with_new_bytes_lands_both_and_load_uses_newest`.
  - An unavailable sensor-day is recorded, never requested and has no slice row: `test_unavailable_sensor_is_recorded_and_not_requested`.
  - An empty body over a filled slice is refused unless `--allow-empty`: `test_empty_body_over_a_filled_slice_needs_allow_empty`.
  - `load` with nothing landed fails at the load step: `test_load_with_nothing_landed_fails_at_the_load_step`.
  - Bad input exits 2 and writes no run: `test_bad_input_exits_2_without_a_run` (six cases) and `test_missing_dsn_exits_2`.
  - Help lists the options: `test_help_lists_options`.
  - The key never reaches the log, the output, the fetch log or the run row: `test_key_never_reaches_log_or_output` and `test_key_in_exception_text_is_scrubbed_everywhere`.

## Why

- The CLI is a plain Python program and Dagster will only call it (ADR 0001). The run record, the landing and the load all live in the commands, so a run from a terminal and a run from the scheduler write the same `meta.run` row. Rejected: recording runs in Dagster's own metadata, which would leave manual runs unrecorded and tie the history to the orchestrator.
- Every NRT version is kept. A FIRMS SP body later replaces the NRT rows for a sensor-day, and the replacement cannot be undone (design section 7). Landing each fetch as a new file under a new `as_of` directory means the raw history stays, so an earlier NRT body can be inspected after SP arrives. Rejected: overwriting one file per sensor-day, which would lose the only copy of what NRT reported.
- `load` reads the newest `meta.fetch_log` row rather than the newest file on disk, so the database says which body was loaded and its sha256 is checked against the file before parsing. Rejected: listing the directory, which cannot tell a finished landing from a partial one.
- PostGIS and PROJ versions go on every run row, because the 4326 to 9473 transformation depends on the PROJ grids and version in use (design section 6). If a figure changes between two runs with the same code, the run rows show whether the transformation environment changed. The git sha and the uv.lock hash cover the code and Python side.
- Abandoned-run recovery follows the pattern used in swan-wetland-change: the start of the next run sweeps stale `running` rows to `abandoned` after a fixed age. Rejected: a heartbeat or a separate reaper job, which adds a moving part for a pipeline that runs once a day. The 6 hour limit is longer than any normal run of this pipeline, so a live run is not swept.
- Exception text is never stored in `meta.run`. Only the step name and the counts are, because an exception message could carry a URL with the key in it. The message goes to the log and stderr, scrubbed.
- Unavailable sensor-days are counts, not rows. A slice row says "this sensor-day was loaded from this body". Writing one for a day that has no body would claim something that did not happen, and `core.hotspot_slice` has a not-null sha256.
- Arguments are checked before `runlog.start`, so a typo does not leave a run row behind.

## How to check

The db tests need the test server, so run `scripts/db-up` first. It prints nothing and exits 0 when the server is ready.

```
scripts/db-up
uv run pytest -q tests/test_runlog.py tests/test_cli_hotspots.py
```

Expected last line: `37 passed` with no failures and no skips. It takes about a minute.

```
uv run fire-exposure hotspots --help
```

Expected: a usage line `Usage: fire-exposure hotspots [OPTIONS]`, then the options `--date` (required), `--sensor`, `--area` (default `wa`), `--allow-empty` and `--dsn` (env var `FIRE_EXPOSURE_DSN`). `fire-exposure --help` lists `fetch`, `load` and `hotspots` among the commands.

A missing database setting is a usage error:

```
env -u FIRE_EXPOSURE_DSN uv run fire-exposure load --date 2026-11-18; echo rc=$?
```

Expected: a message that a database DSN is required, then `rc=2`.

```
scripts/scan-identity; echo rc=$?
```

Expected: `rc=0` with no findings listed.

```
uv run pytest -q
```

Expected: the whole suite passes. The test server must be up, and the one test marked `live` is deselected.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: `All checks passed!`, `137 files already formatted` and `Success: no issues found in 26 source files`.

To see a run row after a real fetch, set `FIRMS_MAP_KEY` and `FIRE_EXPOSURE_DSN`, run `uv run fire-exposure hotspots --date <a recent UTC day> --sensor VIIRS_NOAA20`, then query `SELECT status, failed_step, counts, proj_version FROM meta.run ORDER BY started_at DESC LIMIT 1`. Expect `succeeded`, no failed step, and `counts` holding `fetched` and `loaded` entries for the sensor. This step uses the real key, so the tests do not depend on it.

## Likely questions

- Why does every fetch land a new file? SP replaces NRT irreversibly (design section 7), so the only record of what NRT said is the raw file. A new `as_of` directory per fetch keeps every version and never overwrites one. The cost is disk space for repeated identical bodies, which is small for a WA bounding box.
- Why does `load` take the newest `meta.fetch_log` row? The newest fetch is the best current answer, and the log row carries the path and the sha256 that `load` checks before parsing. Ordering is by `as_of`, then `fetched_at`, then id. If the newest body is NRT but the slice already holds SP, `replace_slice` raises `SliceDowngradeError`, so the SP rows stay and the run is marked failed at the load step.
- What happens to an unavailable sensor-day? `data_availability` shows no source covering the day. The sensor-day is added to `counts.unavailable.<sensor>`, no area request is made, no slice row is written and the run can still succeed. `load` skips that sensor in the same run. A later run for the same day can fetch it once FIRMS has the data.
- What does `load` do for a sensor with nothing landed? Without `--sensor`, `load` skips any sensor that has no `meta.fetch_log` row for the day and records it in `counts.unlanded.<sensor>`, so `fetch` then `load` with the same arguments succeeds when a sensor was unavailable at fetch time (the usual case in the M5 backfill, where VIIRS_NOAA21 has no data before its start). With an explicit `--sensor`, a missing body is an error and the run fails at `load:<sensor>`.
- What if the log directory or the database is unreachable? The log file is opened before the run row is inserted, so an unwritable log root exits 1 with a short message and leaves no `running` row. A database error at connect or start also exits 1 with a message. If marking the run failed itself fails, that error is logged and the original failure is still printed, scrubbed of the key.
- How is a failed run recorded? The failing step name (`fetch:<sensor>` or `load:<sensor>`) is set by `runlog.step`, then `fail` writes status `failed`, `failed_step`, `finished_at` and the counts gathered so far. The message goes to the log and stderr, scrubbed of the key, and the command exits 1. The exception text is not stored in the table.
- What if two runs overlap? Both get their own `meta.run` row. Slice writes are serialised by the per-date advisory lock in `replace_slice` (story 10), so two loads for the same date run one after the other and the later body wins unless it is an NRT body over SP. Two fetches write different `as_of` directories. If they land in the same second, `store_raw` accepts identical bytes and raises `LandingConflictError` for different bytes, so one file is never overwritten and the second run fails at its fetch step.
- What if a run is killed? The row stays `running`, since no code ran to close it. The next `start` marks it `abandoned` once it is over 6 hours old. A load killed mid-transaction rolls back, so the previous slice and rows remain (story 10). A fetch killed after landing a file but before its log row leaves an unlogged file, which `load` never reads because it goes through `meta.fetch_log`.
- Why can the key not reach the log? The key is never put in a log message by the code, the fetch log stores a redacted URL (`/***/` in place of the key), and the file handler has `SecretFilter` configured with the key, which masks it in the message, args and exception text. The CLI also replaces the key with `***` in the failure message before it is logged, printed or stored. The two key tests check the log, the output and the run row.
- Why are `FIRE_EXPOSURE_GIT_SHA` and `FIRE_EXPOSURE_UV_LOCK_SHA256` env vars? A container image has no `.git` directory, so `git rev-parse` fails there. S23 and S24b set the values at build time. Outside the image the code falls back to asking git and hashing `uv.lock`, and a value that cannot be found is stored as null, not as an error.
- Why is the kind always `manual`? These commands are the plain CLI, and nothing yet distinguishes a scheduled run from a hand run. The column accepts `daily`, `backfill` and `verify` for the Dagster layer in M4 and the backfill in M5 to use.
- Why do the `OPENER` and `NOW` hooks exist? They let tests serve fake FIRMS responses and fix the fetch time without a network or real clock. Production leaves `OPENER` as None, which means real urllib, and `NOW` returns the current UTC time.
- Why does `fetch` have no `--allow-empty`? Fetching only lands bytes. The empty-over-non-empty rule belongs to the slice replacement, so it is on `load` and `hotspots`.
