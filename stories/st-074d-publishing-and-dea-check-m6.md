---
id: st-074d
title: Publishing and DEA check (M6)
type: epic
priority: P2
depends_on: [st-59bd, st-6e43, st-bd54, st-df13, st-f4a6, st-168e, st-191c]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-12-17
parked_complexity: routine
---
## Description

Milestone M6. Design sections 3 (v1 done items 5 and 6), 4 (Publishing) and 7 (Weekly check against DEA Hotspots). Publishing posture is fixed (ADR 0004): only per-Postal-Area aggregates, hotspots and buffers are public, under ODbL; building-level rows stay internal. The swan-wetland-change public-bucket reversal is why this is fixed early. Terraform is adapted from `~/Documents/accu-tracker/infra/`. Human step H4 applies it.

Board conventions are in epic E0 and AGENTS.md; deployment rules in epic E4.

## Implementation Plan

## Implementation Notes

- 2026-11-20T07:22:25.884Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-59bd,st-6e43,st-bd54,st-df13,st-f4a6), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.

## Questions

- 2026-11-20T05:24:49.482Z: Epic st-074d (Publishing and DEA check (M6)) has no work of its own and no acceptance criteria; it is complete only when its 5 child stories are done (in-review: st-59bd; todo: st-6e43, st-bd54, st-df13, st-f4a6). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
