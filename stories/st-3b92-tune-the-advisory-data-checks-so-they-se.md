---
id: st-3b92
title: Tune the advisory data checks so they separate normal from odd dates
type: task
priority: P2
depends_on: [st-06f9, st-7547]
discovered_from: st-a4a6
touches: [src/fire_exposure/checks.toml, src/fire_exposure/checks.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-23
---

## Description

The st-a4a6 backfill ran `fire-exposure check --date` for all 365 dates from 2020-07-01 to 2021-06-30 on luminosity (raw output under load-checks/st-a4a6/attempt3/checks/). No blocking check failed, but the advisory checks fail so often that the advisory count carries no signal. low_buildings_per_dwelling (min_ratio 0.3) failed on 365 of 365 dates, because OSM building coverage per Postal Area is static and is re-reported every date. exposure_change_vs_previous_date (min_ratio 10, min_abs_change 500) failed on 343 of 365 dates. hotspot_count_above_p99 (percentile 0.99, min_history_days 30) failed on 17 dates, which looks reasonable. The 2026-11-17 to 2026-11-21 load showed the same pattern (ops-log entry for st-83f8). Out of scope for st-a4a6, which only loads and documents the season. The fix is a threshold or reporting change in checks.toml and checks.py, for example reporting static coverage gaps once per building version, or using conditions that a quiet day does not meet.

## Acceptance Criteria

- [ ] For each advisory check
- [ ] docs/ops-log.md records the number of dates in 2020-07-01 to 2021-06-30 on which it fails
- [ ] before and after the change.
- [ ] low_buildings_per_dwelling and exposure_change_vs_previous_date each fail on fewer than 183 of those 365 dates
- [ ] or the ops-log entry gives the reason a higher rate is intended.
- [ ] fire-exposure check exits 0 or 4
- [ ] never 1 or 3
- [ ] for every date from 2020-07-01 to 2021-06-30 after the change.
- [ ] Unit tests cover each changed threshold or reporting rule
- [ ] and uv run pytest -q passes.
- [ ] docs/walkthroughs/<NN>-advisory-check-thresholds.md exists with the H2 sections What changed
- [ ] Why
- [ ] How to check and Likely questions.

## Implementation Plan

## Implementation Notes

- 2026-11-22T23:19:34.868Z: st-06f9 (S28) resets the low_buildings_per_dwelling min_ratio in checks.toml to the 5th percentile of osm_buildings_per_dwelling over the 2020-21 range and rebuilds the heat mask. Measure the before figures for this story after st-06f9 lands, and tune from there.
- 2026-11-22T23:47:37.965Z: 2026-11-23 from st-06f9: the 5th percentile of non-null osm_buildings_per_dwelling over 2020-07-01 to 2021-06-30 on luminosity is exactly 0 (21348 of 46143 rows are 0), so st-06f9 sets low_buildings_per_dwelling min_ratio to 0.0 as its spec says, which disables the check. This story should choose a threshold that fires (for example a percentile over non-zero ratios, or a rule for postcodes with dwellings but no OSM buildings) and state the reason.
- 2026-11-23T02:34:05.739Z: 2026-11-23: now also depends on st-7547 (live heat-mask rebuild and recompute), so the thresholds are tuned against the post-mask mart.

## Questions
