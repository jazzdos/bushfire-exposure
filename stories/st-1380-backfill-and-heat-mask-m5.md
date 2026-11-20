---
id: st-1380
title: Backfill and heat mask (M5)
type: epic
priority: P1
depends_on: [st-06f9, st-a4a6, st-dcd8]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
parked_complexity: routine
---
## Description

Milestone M5. Design sections 3 (v1 done item 4) and 6 (False positives). The FIRMS SP archive through the area API for 2020-07-01 to 2021-06-30, the WA 2020-21 season, including Wooroloo (from 1 February 2021, local time). Runs on luminosity through a Dagster backfill; the rate limit is 5000 transactions per 10 minutes. Past seasons use the current OSM building version, which the README and walkthroughs must say.

Board conventions are in epic E0 and AGENTS.md; deployment rules in epic E4.

## Implementation Plan

## Implementation Notes

- 2026-11-20T07:22:26.174Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-06f9,st-a4a6,st-dcd8), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.

## Questions

- 2026-11-20T05:24:49.565Z: Epic st-1380 (Backfill and heat mask (M5)) has no work of its own and no acceptance criteria; it is complete only when its 3 child stories are done (todo: st-06f9, st-a4a6, st-dcd8). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
