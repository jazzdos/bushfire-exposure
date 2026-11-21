---
id: st-2870
title: Re-request dates whose NRT slices are now covered by SP
type: feature
epic: st-06c6
priority: P1
depends_on: [st-b2da, st-591e]
touches: [docs/walkthroughs/36-sp-catchup.md, src/fire_exposure/catchup.py, src/fire_exposure/cli/sp_catchup.py, src/fire_exposure/orchestration/asset_checks.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/steps.py, tests/test_orchestration_checks.py, tests/test_sp_catchup.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 5 (re-run rule 1) and section 14. FIRMS SP arrives 2 to 5 months after the day, as a separate `*_SP` source, so the daily 5-day re-pull never reaches it. This story drives the NRT to SP replacement that re-run rule 2 and `mart.exposure_history` already support.

- `src/fire_exposure/catchup.py`: `sp_due(conn, availability, area) -> list[date]` returns the UTC dates where some sensor in `sensors_for(area, date)` has a `core.hotspot_slice` with `product = 'NRT'` and the sensor's SP range in the availability table (S09) now covers the date. Oldest first.
- Dagster schedule `sp_catchup`, Sundays 04:23 UTC: fetches availability once (S09's daily cache), then yields RunRequests for at most `SP_CATCHUP_MAX_DATES = 60` due dates per firing (a constant in `catchup.py`, oldest first), each a partition run so S24a's `dagster/partition` limit applies. The partition run itself routes to SP through `route` (S09), so no new fetch path is added.
- CLI: `fire-exposure sp-catchup [--dry-run]` prints the due dates and, without `--dry-run`, runs `hotspots` and `exposure` for each.
- A due date that stays due after a run (SP fetch failed or returned unavailable) is logged. An advisory asset check `nrt_overdue`, built on S22's check framework, counts sensor-days more than 7 months old that are still NRT while that sensor's SP range reaches past them.

## Acceptance Criteria

- [ ] With NRT slices for D-2 to D+3 and a fake availability whose NOAA-20 SP range ends at D, `sp_due` returns exactly D-2, D-1 and D (db test).
- [ ] A date whose slice is already SP is not returned, and a NOAA-21 date with no `VIIRS_NOAA21_SP` row in availability is not returned (db test).
- [ ] Evaluating `sp_catchup` with 75 due dates yields 60 RunRequests, the oldest 60, each with its `partition_key`.
- [ ] Running `sp-catchup` with a fake opener serving the S06 SP fixture turns the slice's `product` to `SP` and adds one `mart.exposure_history` version for that date (db test).
- [ ] When the fake SP body for a due date is header-only, the run succeeds, the slice becomes `SP` with `row_count` 0, and the date is no longer due (db test).
- [ ] A test shows the schedule fires on Sundays at 04:23 UTC.
- [ ] With one NOAA-20 slice 8 months old still NRT and SP coverage past it, `nrt_overdue` returns a warning with count 1; with the slice turned to SP it passes (db test).
- [ ] `docs/walkthroughs/36-sp-catchup.md` exists with the four walkthrough headings.

## Implementation Plan

# st-2870 plan: SP catch-up

All paths are relative to the story worktree (`.worktrees/st-2870`). Pointers in the story were checked against the code: S09 (`sources/firms.py`: `sensors_for`, `availability`, `route`), S21/S22 (`orchestration/definitions.py`, `asset_checks.py`, `steps.py`, `resources.py`, `alerts.py`) and migration 1001 (`core.hotspot_slice` with `product`, `row_count`) all exist. No new migration. `meta.run.kind` allows only daily/backfill/verify/manual, so an sp_catchup schedule run is recorded as kind `daily` by `steps.run_kind` (it keys on any `dagster/schedule_name` tag); accepted, noted in the walkthrough. `alerts.kuma_heartbeat` pings only for `daily_refresh`, so sp_catchup runs send no heartbeat.

## Design

- `src/fire_exposure/catchup.py` (new, library, holds all SQL):
  - `SP_CATCHUP_MAX_DATES = 60`, `OVERDUE_MONTHS = 7`.
  - `sp_due_slices(conn, availability, area: str) -> list[tuple[date, str]]` (area is the area key such as "wa"): NRT slices of the area's sensors, kept when `sensor in firms.sensors_for(area, date)` and `availability.get(f"{sensor}_SP")` has `first <= date <= last`. Sorted by (date, sensor).
  - `sp_due(conn, availability, area) -> list[date]`: unique dates of `sp_due_slices`, oldest first.
  - `nrt_overdue_count(conn, availability, area, today: date) -> int`: NRT slices with `utc_date < today - 7 months` that pass the same coverage test.
- `src/fire_exposure/cli/sp_catchup.py` (new): `sp-catchup [--dry-run] [--area wa] [--dsn]`. Needs DSN and `FIRMS_MAP_KEY` (exit 2 if missing). Fetches availability once (daily cache), prints due dates one per line plus a count line. Without `--dry-run`, per due date runs `hotspots._validate` and `hotspots._execute(do_fetch=True, do_load=True)` restricted (`--sensor`) to the sensors due on that date (so no needless FIRMS transactions), then computes exposure on its own run (`runlog` + `compute_exposure`, default profile). A failing date is recorded and the loop continues. After the loop it recomputes due slices; any attempted slice still due is logged (logger.warning and echoed). Exit 1 if any date failed, else 0.
- `src/fire_exposure/orchestration/steps.py`: add `sp_due_dates(dsn, *, key, opener, paths) -> list[date]` (opens a connection, fetches availability, calls `catchup.sp_due`). No SQL words.
- `src/fire_exposure/orchestration/definitions.py`: add `sp_catchup_job` (same selection as `daily_job`, name `sp_catchup_assets`) and schedule `sp_catchup` (`23 4 * * 0`, UTC, default status stopped) taking resources `database`, `firms_key`, `paths`, `opener`. It takes the first `SP_CATCHUP_MAX_DATES` due dates and yields `dg.RunRequest(run_key=f"sp:{key}@{tick date}", partition_key=key)` (the partition_key sets the `dagster/partition` tag). Register job and schedule in `defs`; update the module docstring counts.
- `src/fire_exposure/orchestration/asset_checks.py`: add advisory `nrt_overdue` on `hotspots` (WARN, non-blocking, `partitions_def=DAILY` like `hotspot_freshness`), resources database/firms_key/paths/opener, wrapped in `steps.failures_scrubbed`. It fetches availability, calls `catchup.nrt_overdue_count(conn, availability, steps.AREA_KEY, today_utc)` and returns `passed = count == 0`, severity WARN, metadata `count`. Exported as `SP_CHECKS = [nrt_overdue]`, deliberately NOT appended to `ALL_CHECKS` so `test_every_s19_check_is_covered_exactly_once` and the `_chain` helper in tests stay valid. `Definitions(asset_checks=[*ALL_CHECKS, *SP_CHECKS])`.
- Small extension of touches, named per the brief: `tests/test_orchestration_checks.py` `test_definitions_resolve_with_the_checks_in_the_daily_job` asserts the graph check keys `== SEVEN`; change it to `== {*SEVEN, "nrt_overdue"}` (the `>= SEVEN` job assertion stays). Nothing else outside the touches list.

## Steps and what each test proves (all in `tests/test_sp_catchup.py`, no network, fake openers only)

1. Batch 1, catchup.py + db tests:
   - D-2..D+3 NRT slices for VIIRS_NOAA20 with SP range ending at D: `sp_due` returns exactly D-2, D-1, D, oldest first.
   - An SP slice is not returned; a NOAA-21 NRT slice with no `VIIRS_NOAA21_SP` row is not returned; a sensor outside `sensors_for` for the date (SNPP after its `until`) is not returned.
   - `nrt_overdue_count`: one 8-month-old NRT NOAA-20 slice with SP coverage gives 1; slice turned to SP gives 0; a 6-month-old NRT slice gives 0.
2. Batch 2, CLI + db tests:
   - Fake opener serving availability plus the S06 SP fixture (`tests/fixtures/firms/viirs_noaa20_sp.csv`, acq_date 2019-10-01) for the `VIIRS_NOAA20_SP` URL: `sp-catchup` flips the slice to `SP` and adds exactly one more `mart.exposure_history_version` row for that date.
   - Header-only SP body: exit 0, slice `SP` with `row_count` 0, date no longer due.
   - `--dry-run` prints the date and changes nothing (slice still NRT, no run rows, no area fetch calls).
   - SP unavailable after a failed fetch: date stays due, a "still due" line is logged/echoed, FIRMS key never appears in output or log.
   - Missing key or DSN exits 2; `--help` lists `sp-catchup`.
3. Batch 3, orchestration + walkthrough:
   - 75 due dates evaluated through the `sp_catchup` schedule yield 60 RunRequests, the oldest 60, each with `partition_key` equal to its date and `dagster/partition` tag.
   - Schedule metadata: cron `23 4 * * 0`, UTC, default status stopped; croniter from a Saturday yields Sundays 04:23 UTC.
   - `nrt_overdue` check: count 1 gives passed False, severity WARN, metadata count 1; after the slice becomes SP it passes. It is non-blocking and attached to `hotspots`.
   - `definitions.defs` still validates (existing `test_definitions_validate_exits_zero`), `test_orchestration_has_no_sql` and `test_orchestration_files_hold_no_sql_words` still pass.
   - Walkthrough test: `docs/walkthroughs/36-sp-catchup.md` has the four H2 headings in order and no em dash.
4. Gate: `uv run pytest -q` (Colima up, `scripts/db-up`), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` (ignore the known `stories/st-445e-*.md` line 54 hit; never edit `stories/`).

## Implementation Notes

- 2026-11-21T15:20:01.229Z: Built via build-flow in three serial batches (catchup library, sp-catchup CLI, Dagster schedule and nrt_overdue check). Verification: 798 passed, 3 deselected; ruff, ruff format and mypy clean. Touches extension: tests/test_orchestration_checks.py, one assertion now includes nrt_overdue. sp_catchup runs are recorded as meta.run kind daily and send no Kuma heartbeat. The schedule test passes resources through a Definitions repository def and sets dummy alert URLs; croniter is not installed, so fire times use Dagster's cron_string_iterator. Committed f1166bb.

## Questions
