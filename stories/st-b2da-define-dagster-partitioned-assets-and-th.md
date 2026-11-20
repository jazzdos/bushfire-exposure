---
id: st-b2da
title: Define Dagster partitioned assets and the daily schedule
type: feature
epic: st-06c6
priority: P1
complexity: hard
depends_on: [st-f743, st-c9f1]
touches: [src/fire_exposure/orchestration/**, tests/test_orchestration.py, pyproject.toml, uv.lock, docs/walkthroughs/21-dagster.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

- `src/fire_exposure/orchestration/definitions.py`: `DailyPartitionsDefinition(start_date="2020-07-01", timezone="UTC")` so S27 can backfill the 2020-21 season. Partitioned assets `firms_raw`, `hotspots` and `exposure_daily` (exposure and history in one transaction); unpartitioned assets `abs_layers` and `osm_buildings`. Resources: DSN, Paths, MAP_KEY and HTTP opener. Secret values (MAP_KEY, DSN) are passed as `dagster.EnvVar("FIRMS_MAP_KEY")` and `dagster.EnvVar("FIRE_EXPOSURE_DSN")`, never as plain strings, because run config is visible in the webserver, which has no login. Each asset calls the same functions as the CLI; no SQL in the orchestration package.
- Schedule `daily_refresh` at 02:17 UTC yielding RunRequests for the 5 previous UTC dates (design section 5, rule 1). Monthly schedule for `osm_buildings` on the 3rd at 03:41 UTC.
- Every run is a partition run, so Dagster tags it `dagster/partition=<date>`; S24a limits concurrency on that tag. No custom date tag.
- Add `dagster`, `dagster-webserver` and `dagster-postgres` pinned in lockstep: `dagster` and `dagster-webserver` to one minor (`==1.N.*`) and `dagster-postgres` to the paired minor from the same Dagster release (`==0.M.*`); the walkthrough names the release. Upper bounds follow the accu-tracker duckdb 2.0 lesson.

## Acceptance Criteria

- [ ] `uv run dagster definitions validate -m fire_exposure.orchestration.definitions` exits 0.
- [ ] `materialize()` of `firms_raw`, `hotspots` and `exposure_daily` for the partition of the S06 NRT fixture's `acq_date`, with a fake opener serving that fixture and reference rows inserted directly (one Postal Area, one mesh block and one building within 1 km of the first fixture hotspot), leaves rows in `core.hotspot` and `mart.exposure_daily` (db test).
- [ ] With `FIRMS_MAP_KEY` and `FIRE_EXPOSURE_DSN` set to marker values, neither marker appears in the run's `run_config` or in any event log entry after that materialization (db test).
- [ ] Materializing the same partition twice leaves table checksums unchanged (db test).
- [ ] Evaluating `daily_refresh` at a fixed time gives RunRequests for exactly the 5 previous UTC dates, each with its `partition_key`.
- [ ] Each dagster package in `pyproject.toml` is pinned with `==X.Y.*`.
- [ ] A test asserts no file in `src/fire_exposure/orchestration/` contains `SELECT`, `INSERT` or `DELETE`.
- [ ] `docs/walkthroughs/21-dagster.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
