---
id: st-7a46
title: Going public (M7)
type: epic
priority: P2
depends_on: [st-12b3, st-536e, st-5344]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-12-08
parked_complexity: routine
---
## Description

Milestone M7. Design sections 9 (M7) and 11 (gitleaks is not built yet). The visibility flip happens only on Jarrod's ask (human step H6); no story changes repo visibility.

Board conventions are in epic E0 and AGENTS.md.

## Implementation Plan

## Implementation Notes

- 2026-11-20T07:22:26.754Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-12b3,st-536e), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.
- 2026-12-07T04:43:55.212Z: History clean-up input (2026-12-07): recorded plans put the worktree home path into board files in commits 6d07069 (stories/st-bd54..., line 37) and 75ed2e2 (stories/st-550e..., Implementation Plan heading). Both are scrubbed in the working tree; the history rewrite before going public must cover them.
- 2026-12-08T15:40:31.626Z: Closed per option (c) approved 2026-11-20: all three child stories are done. st-536e added the gitleaks config and scripts/scan-history. st-12b3 finished the README with the architecture diagram and the live-site screenshot. st-5344 rewrote local history on 2026-12-08 (Jarrod's option a) to drop six home paths, and added the per-commit identity scan. On 2026-12-08 at 15:40Z scripts/scan-history exited 0 on main: gitleaks found no leaks in 206 commits, and scan-identity found nothing in the tree or in any commit. origin/main is still 8cfd44b, an ancestor of main, so the next push is a fast-forward. Pushing main and the visibility flip (H6) are Jarrod's steps and are not done here.

## Questions

- 2026-11-20T05:24:49.726Z: Epic st-7a46 (Going public (M7)) has no work of its own and no acceptance criteria; it is complete only when its 2 child stories are done (todo: st-12b3, st-536e). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
