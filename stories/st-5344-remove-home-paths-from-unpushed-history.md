---
id: st-5344
title: Remove home paths from unpushed history before the public flip
type: chore
epic: st-7a46
priority: P2
depends_on: []
discovered_from: st-7a46
touches: [AGENTS.md, docs/ops-log.md, docs/walkthroughs/34-secret-scan.md, docs/walkthroughs/57-scan-identity-allowlist.md, docs/walkthroughs/64-history-home-paths.md, scripts/scan-history, scripts/scan-identity, tests/test_history_rewrite_records.py, tests/test_scan_history.py, tests/test_scan_identity.py]
exclusive: true
created: 2026-12-07
updated: 2026-12-08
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
- 2026-12-08T15:01:33.307Z: Lease heartbeat: st-5344 work running in the orchestrator session.
- 2026-12-08T15:21:25.957Z: Rewrite done once on 2026-12-08: main a4a68c7 became 51ec69c with the same tree id b962cba; 203 commits; 72 ids changed; origin/main 8cfd44b still an ancestor; the per-commit identity scan is clean (checked independently by the orchestrator as well). Work committed on story/st-5344. Build verification: 1496 passed, 1 skipped, 3 deselected; ruff, format and mypy clean. The old shipped sha b4332c4 is now 3ff0f78 on main; deploy/ship.sh can only ship the new ids. Nothing pushed. Running story done.

## Implementation Plan

# st-5344 plan: remove home paths from unpushed history

Verified in `.worktrees/st-5344` on 2026-12-08. Main and story/st-5344 are both a4a68c7. `story board` shows only st-5344 in progress. `git worktree list` shows the main checkout and `.worktrees/st-5344`. The only refs are main, story/st-5344 and origin/HEAD and origin/main at 8cfd44b. There are 203 commits, all unsigned. `git log --all -p` is about 4 MB. `git-filter-repo` is absent, but `uvx --from git-filter-repo git-filter-repo` works and supports `--refs`, `--partial` and `--preserve-commit-hashes`. `gitleaks` is on PATH on lux but CI does not install it.

## Pointers checked against reality

- `scripts/scan-history` runs gitleaks over all refs, then `scripts/scan-identity`, which scans tracked files at the working tree only. That gap is why the six commits passed on 2026-12-08.
- `scripts/scan-identity` holds the regex and the three `drop` filters inline. `tests/test_scan_identity.py` builds temp repos with `make_repo` and `run_scan`, and builds home-path strings at runtime so the test file does not match itself.
- No test covers `scripts/scan-history`.
- The story CLI (plugin `lib/*.mjs`, read-only) stores no commit ids. `story done` runs `git merge --no-ff story/<id>` into main. It checks that the branch is ahead of main with `rev-list --count`. It detects a merged story with `git branch --merged` and `merge-base --is-ancestor`, or by grepping merge-commit messages `story <id>: ...`. No claim base sha is stored. Rewriting keeps messages and moves story/st-5344 onto the rewritten main, so none of these checks break.
- `deploy/ship.sh` takes a 40-character sha. It requires `git cat-file -e` and `merge-base --is-ancestor <sha> main`. After the rewrite the old shipped sha b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3 is no longer on main, so `ship.sh` cannot re-ship it. The next ship uses the new sha. Luminosity release directories and images stay named by the old shas. No luminosity action is part of this story. The ops-log section and walkthrough must say this. A rollback means repointing `current` to an existing release directory, not running `ship.sh` with an old sha.
- Several tests pin old shas as literals, for example `SHIPPED_SHA` in `tests/test_hotspots_fix_shipped_records.py`. The rewrite does not change blobs at the tip, so those tests stay green. The map in the ops log covers the quoted ids.
- The story commit-message rewrite is skipped on purpose. Use `--preserve-commit-hashes` so every quoted id in every commit message and every doc is an old id, covered by one map.

## Deviation from the 2026-12-08 note, set by the orchestrator

Agents do not commit. The scan-history change stays uncommitted in `.worktrees/st-5344` during the rewrite. After the rewrite, story/st-5344 moves to the rewritten tip, which has the same tree id as the old tip. The uncommitted files stay valid. The orchestrator commits everything on story/st-5344 afterwards.

## Steps

1. **Per-commit identity scan with a pinning test (TDD).**
   - Files: `scripts/scan-identity`, `scripts/scan-history`, `tests/test_scan_identity.py`, new `tests/test_scan_history.py`, `AGENTS.md` (one line), and `docs/walkthroughs/34-secret-scan.md` and `57-scan-identity-allowlist.md` (one pointer sentence each).
   - `scripts/scan-identity` gains `--history`. It scans the added lines of every commit on all refs, plus every commit message, with the same regex and the same three drop filters as tree mode. The output is `<40-hex sha>:<path>:<match>`, or `<sha>:commit-message:<match>`. Exit 0 when clean, 1 on a hit, 2 on error.
   - `scripts/scan-history` runs gitleaks, tree-mode `scan-identity` and `scan-identity --history`. It prints one summary line per part and exits 0 only when all three pass.
   - The tests prove:
     - a path added in one commit and removed in the next is invisible to tree mode but reported by history mode;
     - hits on a non-checked-out branch, in commit messages and in evil-merge lines are reported;
     - harmless forms, noreply addresses, lock files and removed lines are not;
     - `scan-history` exits 1 with a "scan-identity (history) FAILED" line when history is dirty and the tree is clean.
   - `scan-history` is tested with a stub `gitleaks` on PATH, so CI needs no gitleaks.
2. **The rewrite, once, in a throwaway clone.**
   - Pre-checks: `story board` shows only st-5344 in progress. `git worktree list` shows exactly the main checkout and `.worktrees/st-5344`. `git for-each-ref` shows only main, story/st-5344 and origin refs. Record OLD_MAIN and OLD_STORY. `scan-identity --history` run on the old repo reports exactly the six commits e8d95bb, 8cc7c5c, c238c99, 85e85eb, 6d07069 and 75ed2e2, one hit each.
   - Make a bundle of all refs in the session scratchpad and verify it. No backup ref goes in the repo.
   - Run `git clone --no-local` into the scratchpad. Run `uvx --from git-filter-repo git-filter-repo --refs refs/heads/main refs/heads/story/st-5344 --replace-text <exprs> --preserve-commit-hashes`. The expression file is in the scratchpad and is never tracked. It uses a regex with a backreference that drops the home prefix and keeps `.worktrees/st-<id>`.
   - In the clone, remove the `origin` remote, then check:
     - `scan-identity --history` is clean;
     - each rewritten tip has the same tree id as the old tip;
     - 8cfd44bea18ddf6a7896c442c1738b3440d92f7a is an ancestor of the new main;
     - the commit count is unchanged;
     - commits before e8d95bb keep their ids;
     - every commit whose tree changed differs only under `stories/`, and only on lines that held the path.
   - If any check fails, move no ref and return needsHumanInput.
   - Then build the quoted-id map: take every 7 to 40 character hex token in tracked files at the old main. Keep the tokens that resolve to a commit whose id changed. Write the map from the filter-repo `commit-map` to the scratchpad. Then fetch the clone's two branches into temporary refs under `refs/tmp/rewrite/`. Move main and story/st-5344 with `git update-ref <ref> <new> <old>`. Delete the temporary refs. Check that `git status` in both checkouts is unchanged apart from the existing dirty files.
3. **Records after the rewrite.**
   - Files: `docs/ops-log.md` (new section dated 2026-12-08), `docs/walkthroughs/64-history-home-paths.md`, new `tests/test_history_rewrite_records.py`.
   - The section records:
     - the decision (option a, Jarrod's choice recorded in the story note);
     - the six commits with old and new ids;
     - the bundle name and sha256, outside the repo;
     - old and new main tips, commit counts and the checks run;
     - the old-to-new map for every quoted id;
     - the `ship.sh` and luminosity note;
     - a note that the check in `scan-history` now catches a recurrence, and the same procedure runs again if one appears.
   - The test pins the heading, the six commits, that every id in the quoted-id list appears as an old id in the map with a same-length different new id, the walkthrough headings, and no home path or 12-digit number.
4. **Gates.** `uv run pytest -q`, then `uv run ruff check && uv run ruff format --check && uv run mypy`, then `scripts/scan-identity`, which must print nothing. After the orchestrator commits, `scripts/scan-history` must exit 0, `git merge-base --is-ancestor origin/main main` must exit 0, and the new main tree must equal the old main tree.

## What the tests prove

- `tests/test_scan_identity.py` and `tests/test_scan_history.py`: history mode reports what tree mode cannot, uses the same filters, covers branches, merges and messages, and fails closed.
- `tests/test_history_rewrite_records.py`: the rewrite is recorded and every quoted id is covered by the map.
- Existing tests: the tree at the tip is unchanged.

## Handoff notes for the orchestrator

- Tell Jarrod the bundle path. The scratchpad is cleared on reboot, so he may want to copy it somewhere durable outside the repo.
- Nothing is pushed. Old objects stay in the local object database and reflog until Jarrod chooses to expire and gc. Pushing main after the rewrite is a fast-forward from 8cfd44b.
