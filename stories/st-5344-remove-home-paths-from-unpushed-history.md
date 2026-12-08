---
id: st-5344
title: Remove home paths from unpushed history before the public flip
type: chore
epic: st-7a46
priority: P2
depends_on: []
discovered_from: st-7a46
touches: []
exclusive: true
created: 2026-12-07
updated: 2026-12-07
parked_complexity: routine
---
# Remove home paths from unpushed history before the public flip

## Description

The 2026-12-07 note on epic st-7a46 says the history must be cleaned before the repo goes public (human step H6). A scan of every commit's added lines on 2026-12-08, using the `scripts/scan-identity` patterns and filters, found six commits that each add one absolute home path, all in story board files written by planner plans or CLI notes:

| Commit | Date | File |
|---|---|---|
| e8d95bb | 2026-11-23 | stories/st-06f9-build-the-static-heat-source-mask-from-d.md |
| 8cc7c5c | 2026-11-28 | stories/st-ae73-ship-main-to-luminosity-before-the-first.md |
| c238c99 | 2026-12-02 | stories/st-845d-switch-the-exposure-building-count-to-th.md |
| 85e85eb | 2026-12-02 | stories/st-845d-switch-the-exposure-building-count-to-th.md |
| 6d07069 | 2026-12-06 | stories/st-bd54-publish-the-site-to-s3-after-each-daily.md |
| 75ed2e2 | 2026-12-07 | stories/st-550e-point-site-readers-to-emergency-wa-for-c.md |

No commit adds an email, an IP or any other identity hit. The same day `scripts/scan-history` passed: gitleaks found no leaks in 200 commits, and `scripts/scan-identity` on the working tree printed nothing. `scripts/scan-history` checks identity on the working tree only, so it cannot catch these six commits.

None of the six commits has been pushed. origin/main is 8cfd44b (2026-11-21), and local main is 156 commits ahead of it. A rewrite that starts after 8cfd44b keeps that commit as an ancestor, so the next push of main is a fast-forward and needs no force push. The rewrite still gives new ids to every commit from e8d95bb onwards: 68 commits on 2026-12-08, and more as stories merge. Commit ids are quoted in `docs/ops-log.md`, the walkthroughs, the story notes and the evidence files, and luminosity release directories are named by full sha (`deploy/ship.sh`). Old ids quoted inside rewritten commits cannot be updated in the same pass. Open story branches and worktrees must be rebased or closed first.

This is a human decision because it rewrites every commit id since 2026-11-23. Pushing main, and the flip itself, are Jarrod's steps.

## Acceptance Criteria

- [ ] Jarrod's chosen approach is recorded in a story note before anything is rewritten.
- [ ] If history is rewritten: it runs only when `story board` shows no story in progress and `git worktree list` shows only the main checkout, after a backup ref or bundle of the old main is made outside the repo. Afterwards a scan of every commit's added lines with the `scripts/scan-identity` patterns and filters finds no hit, `scripts/scan-history` exits 0, `git merge-base --is-ancestor origin/main main` exits 0, and the tree of the new main is byte-identical to the old main except for the six board-file lines.
- [ ] If history is rewritten: `docs/ops-log.md` gets a new section recording the rewrite, the old-to-new id map for every commit id quoted in tracked docs, and the date. Quoted ids in current docs are either updated to the new ids or covered by that map.
- [ ] `scripts/scan-history` also scans the added lines of every commit with the identity patterns, so this cannot recur unseen, with a test that pins it.
- [ ] `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` prints nothing.

## Orchestrator context (2026-12-08)

- Never push to origin; Jarrod pushes. Never change repo visibility (H6).
- Never print or save secrets. Tracked files never hold a home path, an email, an IP, an ssh username or a 12-digit number; write `.worktrees/st-<id>` in place of a worktree home path.
- Board files under `stories/` are CLI-only. Agents do not commit; the orchestrator commits.

## Questions

- 2026-12-07T17:57:24.801Z: History clean-up before going public (6 unpushed commits each add one home path in a story board file; none is on origin, so a push after a rewrite is a fast-forward). Options: (a) rewrite local main with git filter-repo, replacing those six lines with .worktrees/st-<id>, at a time with no story in progress; this renumbers every commit since 2026-11-23 (68 today), so quoted commit ids in the ops log and walkthroughs get an old-to-new map; (b) keep this repo private with full history and make the public repo from a single snapshot commit; (c) squash everything since origin/main 8cfd44b into one commit before the push; (d) leave history as is, since the paths show only the local account name. Recommended: (a), run just before H6. Which one?

## Implementation Notes

- 2026-12-07T23:37:03.143Z: Answer 2026-12-08: Jarrod chose option (a), rewrite local main. Timing: the story is exclusive, so it runs in the first gap with no other story in progress (after st-34c7 closes, before st-6e43). If a new home path lands in a commit before H6, the per-commit check this story adds to scripts/scan-history flags it, and the same procedure runs again. Clarifying the second AC: 'no story in progress' means none other than st-5344, and 'only the main checkout' means the main checkout plus .worktrees/st-5344. Steps: (1) Commit the scan-history change and its test on story/st-5344 first. (2) Make a bundle of all refs, git bundle create --all, in the session scratchpad outside the repo. Make no backup ref inside the repo, because a ref there could be pushed. (3) Do the rewrite in a throwaway git clone --no-local, never in the main checkout: git-filter-repo ends with reset --hard there, which would discard the CLI's uncommitted board files. git-filter-repo is not installed; uvx --from git-filter-repo git-filter-repo works. Use --replace-text to put .worktrees/st-<id> in place of the worktree home path, on refs main and story/st-5344 only. (4) In the clone, check four things: the per-commit identity scan is clean; each rewritten tip has the same tree id as the old tip; origin/main 8cfd44b is an ancestor of the new main; the commit count is unchanged. (5) Fetch the clone's branches into temporary refs, move main and story/st-5344 with git update-ref <ref> <new> <old>, then delete the temporary refs. With equal tree ids both checkouts stay consistent. (6) Build the old-to-new id map from the filter-repo commit-map for every commit id quoted in tracked docs, then write the ops-log section and walkthrough on story/st-5344 after the rewrite. Never push; Jarrod pushes.
