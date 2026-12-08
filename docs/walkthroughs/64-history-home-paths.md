# 64 History home paths

## What changed

- `scripts/scan-identity --history`: a new mode that scans the added lines of every commit reachable from any ref, and every commit message, with the same patterns and filters as the tree mode. Output lines are `<sha>:<path>:<match>` or `<sha>:commit-message:<match>`. Exit 0 is clean, 1 is a match, 2 is a usage error or a failed scan. Without the flag the script scans the working tree as before.
- `scripts/scan-history`: now also runs `scripts/scan-identity --history` and prints a third summary line. It exits 0 only when gitleaks, the tree scan and the history scan are all clean.
- Tests: `tests/test_scan_identity.py` covers the history mode (a path added and removed later, merge commits, messages, filters, usage errors) and `tests/test_scan_history.py` covers the wiring and exit codes.
- The rewrite: local main and story/st-5344 were rewritten once with git-filter-repo in a throwaway clone. Six commits each added one home path in a story board file, and the paths now read `.worktrees/st-<id>`. 72 commit ids changed from e8d95bb onwards. The commit count (203) and the tree id (`b962cba340a5b2f02f965990a2dfe9b7cfb8ba81`) are the same as before. Nothing was pushed.
- `docs/ops-log.md`: the entry `2026-12-08 History rewritten to remove home paths`, with the six commits, the method, the checks, the old-to-new commit id map and the acceptance criteria.
- `tests/test_history_rewrite_records.py`: pins the entry, the map and this file.
- `AGENTS.md` and walkthroughs 34 and 57: one line each for the new mode.

## Why

Jarrod chose option (a) of the story question on 2026-12-08.

- **(a) Rewrite local main.** It keeps the real history, and `origin/main` 8cfd44b stays an ancestor, so the next push of main is a fast-forward and needs no force. Only the six paths change. The price is new ids from e8d95bb onwards, which the map in the ops log covers.
- **(b) A single snapshot for the public repo.** It would lose the history that the ops log and walkthroughs refer to.
- **(c) Squash everything since 8cfd44b.** It would lose the same history and would also rewrite every id.
- **(d) Leave it.** The paths show only the local account name, but the repo goes public at H6 and the rule in `AGENTS.md` is that tracked files hold no home path. A path in an old commit is still public.

The history mode exists so this cannot recur unseen. The tree scan misses a path that one commit adds and a later one removes.

## How to check

The db tests need the test server, so run `scripts/db-up` first for the full suite.

```
git merge-base --is-ancestor 8cfd44bea18ddf6a7896c442c1738b3440d92f7a main; echo $?
```

Expected: `0`.

```
scripts/scan-identity --history
```

Expected: no output and exit 0.

```
scripts/scan-history
```

Expected: gitleaks reports no leaks, and the last three lines read `scan-history: gitleaks clean`, `scan-history: scan-identity clean` and `scan-history: scan-identity (history) clean`. Run it on a clean checkout, because uncommitted board files can make the tree scan fail.

```
git rev-parse 'main^{tree}'
```

Expected: `b962cba340a5b2f02f965990a2dfe9b7cfb8ba81`, the tree id recorded in the ops log.

```
uv run pytest -q tests/test_history_rewrite_records.py tests/test_scan_history.py tests/test_scan_identity.py
```

Expected: every test passes, with no failures.

## Likely questions

- **Where is the backup?** In a bundle of all refs named `pre-rewrite-all.bundle`, kept outside the repo, with the sha256 recorded in the ops log. There is no backup ref in the repo, because a ref there could be pushed. The old main is also reachable through the reflog of main in the main checkout, but that copy lasts only about 30 days by default, because the gc settings are unset. The bundle sits in the orchestrator scratchpad on lux, which a reboot of lux clears, so copy it somewhere durable outside the repo and check its sha256 against the ops log if you want the old history kept.
- **Why do the commit ids quoted in older docs not resolve?** Each commit from e8d95bb onwards has a new id. The quoted ids in current docs, in commit messages and in the evidence files were deliberately not edited, because a message cannot change without another rewrite. Read them through the map in the ops log.
- **Can I still ship an old release?** Not by its old id: `deploy/ship.sh` requires the sha to be on main. The luminosity release directories and images keep their old names. A rollback still uses `deploy/ship.sh` with the new id of the target commit from the ops-log map, which builds a new release directory under that id. Repointing `current` by hand does not reinstall the units or restart `fire-exposure.service`, so it does not change the running release. The next ship uses a new id as well.
- **Why was a new commit-id table needed?** The rewrite renumbered 72 commits, and 43 of the ids quoted in tracked files named one of them. One table that covers all of them is easier to keep right than an edit to each quote, and it is the only record that pairs old with new.
- **What if a home path lands again?** `scripts/scan-history` flags it through the history mode before H6. Then the same procedure runs again: a bundle outside the repo, a rewrite in a throwaway clone, the checks, and a new ops-log section.
- **Why no force push?** `origin/main` is still an ancestor of the new main, because the rewrite starts after 8cfd44b. The next push is a fast-forward.
- **Why does history mode scan merges with `--cc` and commit messages?** With `--cc` a merge commit shows only lines that came from neither parent, so a line is not reported again for every merge that carries it, and a line added by a conflict resolution is still reported. Messages are public too, so a path or an email in one is found.
