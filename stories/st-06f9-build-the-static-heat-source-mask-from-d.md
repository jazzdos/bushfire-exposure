---
id: st-06f9
title: Build the static heat-source mask from detection history
type: feature
epic: st-1380
priority: P1
depends_on: [st-a4a6]
touches: [src/fire_exposure/heat_mask.py, src/fire_exposure/sql/transforms/**, src/fire_exposure/profiles.toml, src/fire_exposure/checks.toml, src/fire_exposure/orchestration/**, src/fire_exposure/cli/heat_mask.py, tests/test_heat_mask.py, docs/walkthroughs/28-heat-mask.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 6 (False positives). Rebuild `ref.static_heat_source` from history in `core.hotspot`: 1 km grid cells in EPSG:9473 with detections on at least 16 distinct UTC days in any 365-day window, spread over at least 3 calendar months, so one long fire does not mask its own cells. Both thresholds are initial values in `profiles.toml`, changed only with a reason stated in the walkthrough. The walkthrough reports, for each named industrial site (Alcoa Pinjarra alumina refinery, the Collie power stations, the Karratha gas plant), its coordinates and their source, its cell's highest distinct-day count in any 365-day window, its month spread and whether it is masked. Whether a given site reaches the thresholds is an empirical result, not a target.

Also reset the S19 advisory threshold for `osm_buildings_per_dwelling` in `checks.toml` to the 5th percentile of non-null values in `mart.exposure_current` over the S27 range, rounded down to 0.05, with the query in the walkthrough. SP `type = 2` counts go into the `reason` column as supporting evidence but never mask a cell on their own, because type 2 includes urban detections. Command `fire-exposure ref build-heat-mask` and a Dagster asset run after backfills. After rebuilding on luminosity, recompute the mart for the backfill range; history records the change.

## Acceptance Criteria

- [ ] A cell with detections on 20 days across 4 months is masked; a cell with 20 days inside 3 weeks, a cell with 3 days, and a cell with one SP `type = 2` detection are not (db tests).
- [ ] Under `default`, an NRT hotspot in a masked cell is excluded (db test).
- [ ] Rebuilding twice from the same history gives an identical mask checksum (db test).
- [ ] The walkthrough has the per-site table described above, produced by a query it shows, and every named site whose cell meets both thresholds is masked.
- [ ] `checks.toml` holds the reset ratio threshold, and the walkthrough shows the percentile query and its result.
- [ ] `docs/walkthroughs/28-heat-mask.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
