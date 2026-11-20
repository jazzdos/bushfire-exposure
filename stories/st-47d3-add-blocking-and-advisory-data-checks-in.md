---
id: st-47d3
title: Add blocking and advisory data checks in SQL
type: feature
epic: st-bbd0
priority: P1
depends_on: [st-c9f1]
touches: [src/fire_exposure/checks.py, src/fire_exposure/checks.toml, src/fire_exposure/sql/checks/**, src/fire_exposure/cli/check.py, tests/test_checks.py, docs/walkthroughs/19-checks.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 7 (Data checks). Each check is a SQL file in `src/fire_exposure/sql/checks/` that returns violating rows; `checks.toml` declares its severity and thresholds.

- Blocking: a geometry column with an SRID other than 9473; `buildings_exposed` above the Postal Area's building count for that version. Duplicate mart keys and negative counts cannot be stored (S16 and S17 constraints), so they are covered by schema assertions, not seeded rows.
- Advisory: a `core.hotspot_slice` with product NRT for a sensor-day that has an SP fetch in `meta.fetch_log` (S36's `nrt_overdue` covers the same gap from the other side).
- Advisory: a date's hotspot count above the 99th percentile of that sensor's history; a Postal Area whose `buildings_exposed` in `mart.exposure_current` changed by more than 10 times and by more than 500 against the previous date (pattern: accu-tracker `warn_*` dbt tests); `osm_buildings_per_dwelling` below 0.3 (initial value; S28 resets it from WA history).
- `fire-exposure check --date` prints a table and exits 0 when clean, 3 on any blocking failure, 4 when only advisories fail. The blocking and advisory split follows swan-wetland-change ADRs 0008 and 0012, but the exit code 4 does not: there 4 means nothing was scored and advisories never change the exit code. This project uses 4 for advisory-only on purpose, so the S22 sensor and the S30 job can tell the cases apart; record that in the walkthrough. S22 wraps these as Dagster asset checks.

## Acceptance Criteria

- [ ] For each blocking check, a db test seeds one violation and asserts the check returns it, and asserts it returns nothing on clean data.
- [ ] A schema test asserts the `mart.exposure_daily` primary key on the five key columns and a `CHECK` constraint on each count column (db test).
- [ ] The same for each advisory check.
- [ ] `fire-exposure check` exits 0 on clean data, 3 with a blocking violation and 4 with only an advisory violation (db test).
- [ ] `docs/walkthroughs/19-checks.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
