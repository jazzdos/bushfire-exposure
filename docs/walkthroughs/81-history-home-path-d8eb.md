# 81 History home path d8eb

## What changed

- The rewrite: local main and story/st-9c33 were rewritten once with git-filter-repo in a throwaway clone. Commit ff4ea26 (story st-9fcb: board update) had added one home path in the st-d8eb board file, and the line now reads `.worktrees/st-d8eb`. Three commit ids changed: ff4ea26, the merge of story/st-d8eb and the st-d8eb board update. The commit count (261) and the tree id (`cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7`) are the same as before. Nothing was pushed.
- `docs/ops-log.md`: the entry `2026-12-11 History rewritten to remove a home path`, with the commit, the method, the checks, the old-to-new commit id map and the acceptance criteria.
- `tests/test_history_rewrite_d8eb_records.py`: pins the entry, the map and this file.

## Why

Jarrod's standing answer on st-5344 (2026-12-08) is that if a new home path lands in a commit before H6, the same procedure runs again.

- **Rewrite local main, as for st-5344.** It keeps the real history, and `origin/main` 8cfd44b stays an ancestor, so the next push of main is a fast-forward and needs no force. Only one line changes. The price is three new ids, which the map in the ops log covers.
- **Leave it.** This is not acceptable. The path shows only the local account name, but the repo goes public at H6 and the rule in `AGENTS.md` is that tracked files hold no home path. A path in an old commit is still public.

The history mode of `scripts/scan-identity` caught it. The tree scan printed nothing, because a later commit had already fixed the line in the tree, but the commit that added it was still in history.

## How to check

```
git merge-base --is-ancestor 8cfd44bea18ddf6a7896c442c1738b3440d92f7a main; echo $?
```

Expected: `0`.

```
scripts/scan-identity --history
```

Expected: no output and exit 0.

```
git rev-parse 'bde52ff328bc2d1ccd383e478621a13136de3a5d^{tree}'
```

Expected: `cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7`, the tree id recorded in the ops log. This is the tree of the rewritten tip before the records were committed. The tree of the final main tip differs, because the records add files, so check the tree of that commit and not `main^{tree}`.

```
uv run pytest -q tests/test_history_rewrite_d8eb_records.py tests/test_history_rewrite_records.py
```

Expected: every test passes, with no failures.

## Likely questions

- **Where is the backup?** In a bundle of all refs named `pre-rewrite-all.bundle`, kept outside the repo, with the sha256 recorded in the ops log. There is no backup ref in the repo, because a ref there could be pushed. The bundle sits in the orchestrator scratchpad on lux, which a reboot of lux clears, so copy it somewhere durable outside the repo and check its sha256 against the ops log if you want the old history kept. The old main is also reachable through the reflog of main for about 30 days.
- **Why do the old ids not resolve, and how do I read them?** The three rewritten commits have new ids, and the old ones are only in the old objects and the bundle. The old ids quoted in the board files of st-9c33, st-9fcb and st-d8eb were not edited. Read them through the map in the ops log, which gives the new id for each quoted id.
- **Can I still ship an old release?** None of the rewritten ids was shipped, and luminosity was not touched. `deploy/ship.sh` ships only ids on main, so use the new ids.
- **Why no force push?** `origin/main` 8cfd44b is still an ancestor of the new main, because the rewrite starts after it. The next push is a fast-forward.
- **What if it happens again?** The same procedure runs again: a bundle outside the repo, a rewrite in a throwaway clone, the checks, `git update-ref` with the old value, and a new ops-log section.
