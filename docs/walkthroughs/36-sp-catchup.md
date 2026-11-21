# 36 SP catch-up

## What changed

FIRMS replaces near real time (NRT) hotspot data with standard processing (SP) data two to five months later, published as a separate source `<SENSOR>_SP`. This story finds the NRT sensor-days that SP now covers and replaces them, from the command line and from a weekly Dagster schedule.

New files:

- `src/fire_exposure/catchup.py` holds all the SQL. `sp_due` returns the distinct dates that have an NRT slice SP now covers, oldest first. A slice is due when it is NRT, the sensor is active for the area on that day, and the availability table says `<SENSOR>_SP` covers the day. `nrt_overdue_count` counts NRT slices more than seven months old that SP already covers. `SP_CATCHUP_MAX_DATES` is 60.
- `src/fire_exposure/cli/sp_catchup.py` adds `fire-exposure sp-catchup`, with `--dry-run`, `--area` and `--dsn`.
- `tests/test_sp_catchup.py` tests all of it.
- `docs/walkthroughs/36-sp-catchup.md` is this note.

Changed files:

- `src/fire_exposure/orchestration/steps.py` gains `sp_due_dates`, which fetches the availability table once through the daily cache and calls `catchup.sp_due`.
- `src/fire_exposure/orchestration/definitions.py` gains the `sp_catchup_assets` job and the `sp_catchup` schedule, and registers the new check.
- `src/fire_exposure/orchestration/asset_checks.py` gains the `nrt_overdue` check and the `SP_CHECKS` list.
- `tests/test_orchestration_checks.py` changes one assertion: the asset check keys are now the seven plus `nrt_overdue`.

The schedule runs on Sundays at 04:23 UTC and ships stopped. A later story turns schedules on, on luminosity. Each tick asks `sp_due_dates` for the due dates, keeps the oldest 60, and requests one partition run of `firms_raw`, `hotspots` and `exposure_daily` for each. The run key is `sp:<date>@<tick date>`, so a date that is still due is requested again the next Sunday. The partition run needs no new fetch path: `fetch_firms` already routes each sensor-day to SP through `firms.route` once the availability table covers it.

The CLI differs in one way. It restricts each date to the sensors that are due, so it never refetches an NRT slice that SP does not cover yet. The Dagster partition run fetches every sensor of the day through `route`. A sensor with no SP coverage on that day is routed to NRT again, which replaces the slice with the same data.

The CLI recomputes exposure for each replaced date in its own manual run. A failed date gives exit code 1. A date that is still due after the run is logged and printed, and on its own gives exit code 0.

An `sp_catchup` Dagster run is recorded in `meta.run` with `kind` set to `daily`, because the check constraint has no other fit. It sends no Kuma heartbeat, since the heartbeat follows the `daily_refresh` schedule alone.

`nrt_overdue` is an advisory asset check on `hotspots`. It reports WARN when `nrt_overdue_count` is not zero and carries the count as metadata. It is exported as `SP_CHECKS` and kept out of `ALL_CHECKS` on purpose: the existing tests require `ALL_CHECKS` to be exactly the S19 checks plus `hotspot_freshness`. Because it rides on `hotspots`, it runs wherever the daily and SP jobs run.

## Why

- All the SQL sits in `catchup.py` so that the CLI, the schedule and the check share one definition of "due", and `orchestration/` stays free of SQL as the existing tests require.
- The schedule caps at 60 dates, oldest first, so one tick cannot queue a whole season at once. The oldest dates go first because they are the most overdue. The rejected alternative was no cap, which would flood the run queue after a long gap or a first run on a loaded database.
- The run key carries the tick date. Without it Dagster would skip a date it had already requested, and a date whose run failed would never be retried.
- The schedule ships stopped like the others. Turning it on belongs with the deployment on luminosity.
- The rejected alternative for the Dagster side was a second fetch path that mirrors the CLI's per-sensor restriction. It would duplicate `fetch_firms` for no gain, because replacing a slice with identical NRT data is harmless.
- The check is advisory because an overdue NRT slice is a sign the catch-up is behind, not that the data is wrong. A blocking check would hold back `exposure_daily` for a date that has valid NRT numbers.

## How to check

Run from the repository root with Colima running and `scripts/db-up` done.

```text
uv run pytest -q tests/test_sp_catchup.py
```

Expected: all tests pass. They cover the due query, the 60 date cap and oldest-first order, the schedule metadata and the next three fire times (Sundays 04:23 UTC), the CLI paths, the `nrt_overdue` result before and after a slice becomes SP, and this note's headings.

```text
uv run pytest -q tests/test_orchestration_checks.py
```

Expected: all tests pass, with `nrt_overdue` among the check keys.

```text
uv run fire-exposure sp-catchup --dry-run
```

Expected: the due dates, one per line, then `N dates due` (or `no dates due`). Nothing is fetched and nothing is written.

```text
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Expected: the tests pass, every command exits 0, and the scan prints nothing new.

## Likely questions

**Why 60 dates?** It bounds one tick to roughly a day of work. A backlog drains over several Sundays, oldest first.

**What if a date stays due?** It is requested again the next Sunday, because the run key changes with the tick date. The CLI also logs and prints it as still due. The `nrt_overdue` check goes to WARN once such a slice is more than seven months old.

**Why does the CLI restrict sensors but the Dagster run does not?** The CLI works from the due slices, so it knows which sensors to fetch. The Dagster partition run is the ordinary daily run for that date, and `route` picks SP wherever it is available. Refetching an uncovered sensor returns NRT again and changes nothing.

**Why is the run recorded as `daily`?** The `meta.run` check constraint has no value for SP catch-up, and `daily` is the closest fit.

**Why no Kuma heartbeat?** The heartbeat is a dead-man's switch for the daily schedule. A weekly catch-up run would keep the monitor green by itself.

**Why is `nrt_overdue` outside `ALL_CHECKS`?** The existing tests pin `ALL_CHECKS` to the S19 checks plus freshness. The definitions add `SP_CHECKS` beside it.
