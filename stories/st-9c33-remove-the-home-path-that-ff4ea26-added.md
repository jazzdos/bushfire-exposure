---
id: st-9c33
title: Remove the home path that ff4ea26 added to the st-d8eb board file from unpushed history
type: chore
priority: P2
depends_on: []
discovered_from: st-d8eb
touches: [docs/ops-log.md, docs/walkthroughs/81-history-home-path-d8eb.md, tests/test_history_rewrite_d8eb_records.py]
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

## Verified against the worktree (.worktrees/st-9c33, story/st-9c33 at 8385b28)

- `scripts/scan-identity --history` prints exactly one line: `ff4ea26e5186535fb872ec5216d0438f8e76fa0c:stories/st-d8eb-check-the-first-reported-and-latest-view.md:<home prefix>`. The added line is `## Verified facts (in <home path>/.worktrees/st-d8eb)`. 8385b28 removes it, so the tip tree already reads `## Verified facts (in .worktrees/st-d8eb)`. `git log -S` on the home prefix over that file shows only ff4ea26 and 8385b28.
- main is 8385b28, parent chain 8385b28 -> 42d16f4 (merge; parents ff4ea26 and f51a665) -> ff4ea26. story/st-9c33 is also 8385b28. Both tips have tree `cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7`. `git rev-list --count main` is 261. origin/main is 8cfd44bea18ddf6a7896c442c1738b3440d92f7a. Only main and story/st-9c33 contain ff4ea26. Other refs (chore/st-1fb0-identity-gate, feature/technical-docs, story/st-191c) do not and are not rewritten.
- `uvx` is at ~/.local/bin/uvx and `uvx --from git-filter-repo git-filter-repo --version` works. No tracked file other than the st-9c33 board file quotes ff4ea26, 42d16f4 or 8385b28, so no id in docs or deploy notes needs a separate note beyond the map. `docs/walkthroughs/` ends at 80, so 81 is next. `docs/ops-log.md` is 1253 lines and its last section is `## 2026-12-08 Off-site sync added, not yet shipped`. The new section is appended at the end.
- The template tests are `tests/test_history_rewrite_records.py` (pins the st-5344 section and walkthrough 64) and `tests/test_runbooks.py` (checks links into ops-log headings). A new heading breaks neither. The new test file copies the identity-safety helper pattern from the first one.

## Steps

1. Batch 1, task `rewrite` (history change, no repo file edits, no commits):
   1. Preflight: worktree clean, no other story in progress, main still 8385b28 (or note the real tip and use it as `<old>`), `scripts/scan-identity --history` shows the single ff4ea26 hit.
   2. `git bundle create --all` into a new directory `st-9c33-rewrite` under the session scratchpad, outside the repo. Verify it with `git bundle verify`. Record its sha256.
   3. Write the `--replace-text` rules file in the same scratchpad directory (never in the repo): a literal rule that maps the absolute prefix `<home>/Documents/bushfire-exposure/` to nothing, so the line reads `.worktrees/st-d8eb`.
   4. `git clone --no-local` the repo into a throwaway directory in the scratchpad. Create a local `story/st-9c33` branch from origin/story/st-9c33. In the clone run `uvx --from git-filter-repo git-filter-repo --replace-text <rules> --refs main story/st-9c33 --preserve-commit-hashes`.
   5. In the clone, check: the per-commit identity scan is clean (delete the clone's refs/remotes refs first, since they hold the old main); each rewritten tip has tree `cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7`; `git merge-base --is-ancestor 8cfd44bea18ddf6a7896c442c1738b3440d92f7a main` exits 0; `git rev-list --count main` is 261; the commit-map has exactly the changed ids ff4ea26, 42d16f4 and 8385b28 (plus any board commit landed before the rewrite).
   6. Fetch the clone's two branches into temporary refs under `refs/tmp/st-9c33/` in the real repo. Move refs with `git update-ref refs/heads/main <new> <old>` and `git update-ref refs/heads/story/st-9c33 <new> <old>`. If either compare-and-swap fails, stop and report. Delete the temporary refs. Do not reset or check out anything.
   7. Re-run the checks in the real repo: `scripts/scan-identity --history` prints nothing and exits 0, `scripts/scan-identity` prints nothing, trees equal, ancestor check, count 261, `git status` still clean in the worktree, other refs unchanged, nothing pushed.
   8. Write `result.json` (old-to-new map, old and new tips, tree id, bundle file name and sha256, commit count) in the scratchpad directory and return the same data.
2. Batch 2, task `records` (file edits only, no commits). Test first, then docs:
   1. Write `tests/test_history_rewrite_d8eb_records.py` using the real ids from batch 1. It must fail first. It pins: the ops-log heading `## 2026-12-11 History rewritten to remove a home path` appears once and after the 2026-12-08 off-site section; the section holds each old and new id from the map in a table row, the old and new main tips, the tree id, the bundle name and sha256, 8cfd44b, and the needles `git-filter-repo`, `--replace-text`, `--preserve-commit-hashes`, `git update-ref`, `scripts/scan-identity --history`, `deploy/ship.sh`, `fast-forward`, `Nothing was pushed`; walkthrough 81 exists with title and the four H2 headings in order; both texts are identity-safe (no em dash, no home prefix, no `@`, no 12-digit all-numeric run, no IP other than 127.0.0.1).
   2. Append the ops-log section: why (one hit, the st-5344 standing answer), the old-to-new id table for every rewritten commit with subjects, method (bundle outside the repo with sha256, throwaway clone, filter-repo flags, update-ref compare-and-swap, temporary refs deleted), result (tip ids, equal tree id, count 261, 8cfd44b ancestor so the next push is a fast-forward), the checks and their results, a releases note (deploy/ship.sh ships ids on main only, none of the three ids was shipped, luminosity untouched), an old-objects note (reflog about 30 days, bundle in the orchestrator scratchpad, not durable) and acceptance criteria 1 to 4.
   3. Write `docs/walkthroughs/81-history-home-path-d8eb.md` with `# 81 History home path d8eb` and H2 sections What changed, Why, How to check, Likely questions.
   4. Run the per-task checks. The orchestrator commits.
3. Final verification by the orchestrator: both gates once, including the db-marked tests (Colima up, `scripts/db-up`).

## What each check proves

- Same tree id before and after on both tips: the rewrite changed history only, never content.
- 8cfd44b ancestor of main and count 261: no commit was dropped and the next push is a fast-forward.
- `scripts/scan-identity --history` empty with exit 0: AC 1.
- `tests/test_history_rewrite_d8eb_records.py`: the ops-log and walkthrough records exist, carry the full map, and are identity-safe (AC 3).
- `git for-each-ref` before and after and `git branch -r`: nothing else moved and nothing was pushed (AC 4).

## Implementation Notes

- 2026-12-11T04:38:28.798Z: Lease heartbeat: st-9c33 work running in the orchestrator session.
- 2026-12-11T05:00:49.011Z: Rewrite done in a throwaway clone under the st-5344 standing answer; refs moved by compare-and-swap. Id map: ff4ea26 to 76f8b11, 42d16f4 to 32a4cbd, 8385b28 to bde52ff. Tip tree cf0ed3c unchanged, commit count 261, origin/main 8cfd44b still an ancestor, nothing pushed. Records committed as 02d2dec (ops-log 2026-12-11 section, walkthrough 81, tests/test_history_rewrite_d8eb_records.py). scan-identity and scan-identity --history print nothing. Build verification: 1817 passed, 1 skipped, 3 deselected; ruff, format and mypy clean. Pre-rewrite bundle sha256 b3a084a9e5b8fd79f0aae0341779a4bfe6373d22e29f146694f10275afff618d is in the orchestrator scratchpad, not the repo.
- 2026-12-11T05:18:29.080Z: Lease heartbeat: st-9c33 work running in the orchestrator session.

## Questions
