---
id: st-2870
title: Re-request dates whose NRT slices are now covered by SP
type: feature
epic: st-06c6
priority: P1
depends_on: [st-b2da, st-591e]
touches: [src/fire_exposure/catchup.py, src/fire_exposure/orchestration/**, src/fire_exposure/cli/sp_catchup.py, tests/test_sp_catchup.py, docs/walkthroughs/36-sp-catchup.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Implementation Notes

## Questions
