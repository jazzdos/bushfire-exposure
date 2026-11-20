---
id: st-bbd0
title: Exposure mart (M3)
type: epic
priority: P1
depends_on: [st-47d3, st-694b, st-8d7b, st-c9f1, st-f5e9]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
parked_complexity: routine
---
## Description

Milestone M3: the daily exposure mart, its history and the data checks. Design sections 5 (mart tables, re-run rules 4 and 5), 6 (exposure definition, ABS check, false positives) and 7 (data checks).

A building is exposed at radius r on UTC date d if any part of its footprint is within r of a hotspot from d that passes the filter profile. Counts are of distinct buildings by semi-join, not building and hotspot pairs (geospatial-framework practices P-251 and P-293). Radii come from config (1, 5 and 10 km). The mart key is (utc_date, poa_code_2021, radius_m, building_version_id, filter_profile). A date can hold rows for several building versions (an OSM refresh, the 5-day re-pull, the S36 catch-up months later); the view `mart.exposure_current` (S16) picks, per date, profile `default` and the newest building version computed for that date, and every reader that wants one answer per date (S19 day-over-day check, S31 publishing) reads it. Only aggregates leave the database.

Board conventions are in epic E0 and AGENTS.md.

## Implementation Plan

## Implementation Notes

- 2026-11-20T07:22:27.048Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-47d3,st-694b,st-8d7b,st-c9f1,st-f5e9), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.

## Questions

- 2026-11-20T05:24:49.802Z: Epic st-bbd0 (Exposure mart (M3)) has no work of its own and no acceptance criteria; it is complete only when its 5 child stories are done (todo: st-47d3, st-694b, st-8d7b, st-c9f1, st-f5e9). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
