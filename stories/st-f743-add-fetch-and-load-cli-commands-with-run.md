---
id: st-f743
title: Add fetch and load CLI commands with run records
type: feature
epic: st-dde4
priority: P1
depends_on: [st-c36a, st-7f84, st-c3de]
touches: [src/fire_exposure/cli/hotspots.py, src/fire_exposure/runlog.py, src/fire_exposure/sql/migrations/11*, tests/test_cli_hotspots.py, tests/test_runlog.py, docs/walkthroughs/11-hotspots-cli.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Implementation Notes

## Questions
