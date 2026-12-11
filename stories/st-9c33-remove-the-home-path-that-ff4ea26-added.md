---
id: st-9c33
title: Remove the home path that ff4ea26 added to the st-d8eb board file from unpushed history
type: chore
priority: P2
depends_on: []
discovered_from: st-d8eb
touches: [docs/ops-log.md]
exclusive: true
created: 2026-12-11
updated: 2026-12-11
---

## Description

scripts/scan-identity --history prints one line on 2026-12-11: commit ff4ea26 (story st-9fcb: board update) adds the st-d8eb Implementation Plan heading line 'Verified facts (in <home path>/.worktrees/st-d8eb)' to stories/st-d8eb-check-the-first-reported-and-latest-view.md. The st-d8eb orchestrator recorded a planner plan that named the worktree by its absolute path. The working tree was fixed the same day with story update --plan-file (scripts/scan-identity on the tree prints nothing) but the line stays in history. ff4ea26 is not pushed (origin/main is 8cfd44b). Jarrod's standing answer on st-5344 (2026-12-08 note) covers this case: if a new home path lands in a commit before H6 the same procedure runs again. Follow the st-5344 procedure: run only when no other story is in progress; bundle all refs to the session scratchpad outside the repo; rewrite in a throwaway git clone --no-local with uvx --from git-filter-repo git-filter-repo --replace-text putting .worktrees/st-d8eb in place of the home path on main and this story's branch only with --preserve-commit-hashes; check that the per-commit identity scan is clean and each rewritten tip has the same tree id and 8cfd44b stays an ancestor and the commit count is unchanged; move refs with git update-ref <ref> <new> <old>; record the old-to-new id map in docs/ops-log.md and a walkthrough. Never push.

## Acceptance Criteria

- [ ] scripts/scan-identity --history prints nothing and exits 0
- [ ] main has the same tree id before and after the rewrite and origin/main 8cfd44b is still an ancestor of main
- [ ] docs/ops-log.md records the rewrite with the old-to-new id map for every rewritten commit
- [ ] Nothing is pushed

## Implementation Plan

## Implementation Notes

## Questions
