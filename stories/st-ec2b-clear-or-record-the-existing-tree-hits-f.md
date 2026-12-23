---
id: st-ec2b
title: Clear or record the existing-tree hits from the standards identity scanner
type: chore
priority: P3
depends_on: [st-144d]
discovered_from: st-144d
touches: [.pre-commit-config.yaml, docs/plans/2026-12-09-technical-docs-design.md, docs/walkthroughs/01-test-database.md, docs/walkthroughs/02-project-triad.md, docs/walkthroughs/03-ci.md, docs/walkthroughs/23-image.md, docs/walkthroughs/34-secret-scan.md, docs/walkthroughs/67-runbooks.md, docs/walkthroughs/86-identity-gate.md, docs/walkthroughs/87-identity-tree-hits.md, scripts/db-up, tests/test_adrs.py, tests/test_deploy_config.py, tests/test_hotspots_fix_shipped_records.py, tests/test_hotspots_partition_failure_records.py, tests/test_identity_tree_hits_records.py, tests/test_old_pg_dir_records.py, tests/test_readme_links.py, tests/test_site_live_records.py]
exclusive: false
created: 2026-12-17
updated: 2026-12-23
parked_complexity: routine
---

## Description

Found while planning st-144d. Run from the repo root at main 4e9ae7f, the standards scanner ~/Documents/standards/scripts/identity-scan.sh --all exits 1 with 152 hits: 114 loopback addresses, 14 any-address literals, 22 Linux home-directory prefixes and 2 macOS home-path placeholders. By area: stories 73, tests 41, docs 26, scripts 5, deploy 3, .github 2, README 1, src 1. The new identity story gate and the CI job scan only added lines (--branch and --range), so these do not block work; STANDARDS section 5 says clearing them is separate work.

This repo's own rule and scripts/scan-identity allow the loopback address, and some hits are in deploy configuration and test fixtures where the literal is the meaning (port bindings, DSNs). The 73 hits under stories/ are in board files, which only the story CLI may change. So a full clear needs an owner decision. Options: (a) reword the hits in docs, tests, README and scripts where meaning allows, and propose adding the loopback and any-address literals to the standards ignore list through a git format-patch in docs/handoffs/ that Jarrod applies (no commit in ~/Documents/standards); (b) record a repo exception for the loopback and any-address literals and the closed board files in a decision, and clear only the home-path hits; (c) leave the tree as it is and record why. Recommended: (a) for the home-path hits plus the ignore-list patch. Describe hits by category in all text; never write the literals, or the new gate flags the story's own lines.

## Acceptance Criteria

- [ ] Jarrod's choice among the options in the description is recorded in the story before any file changes
- [ ] Every one of the 152 hits is either cleared or covered by the recorded choice; scripts/identity-scan.sh --all from the repo root exits 0 or prints only hits that choice covers
- [ ] docs/walkthroughs/87-identity-tree-hits.md has the four walkthrough H2 headings and lists the hit counts by category in words
- [ ] uv run pytest -q and the lint gate and the identity gate pass; scripts/scan-identity and scripts/scan-identity --history print nothing

## Implementation Plan

# st-ec2b: clear or cover the existing-tree identity hits

All paths are relative to the story worktree `.worktrees/st-ec2b` unless they start with `~`. Literal addresses and home paths are described in words on purpose. The planner wrote this plan for option (a) with two standards patches. The patch work was removed on 2026-12-23 after Jarrod chose to rely on standards story st-6d03 instead.

## Verified state (main d32f8d5)

- `scripts/identity-scan.sh --all` exits 1 with 152 hits: 114 loopback-address, 14 any-address, 22 Linux home-prefix, 2 angle-bracket placeholders after the macOS users prefix.
- Home-path hits: 24. Six are in tests (one each in `tests/test_adrs.py`, `tests/test_hotspots_fix_shipped_records.py`, `tests/test_hotspots_partition_failure_records.py`, `tests/test_old_pg_dir_records.py`, `tests/test_readme_links.py`, `tests/test_site_live_records.py`). Eighteen are in closed board files. All 18 are a bare prefix, an angle-bracket placeholder or the container path.
- Loopback and any-address hits outside `stories/`: 73 (docs 26, tests 35, `scripts/db-up` 5, deploy 3, `.github` 2, README 1, src 1).
- `scripts/identity-scan.sh` is byte-identical to the standards source.
- Standards board story st-6d03 (status todo, Jarrod's 2026-12-09 decision) will match only private and tailnet address ranges and exclude `stories/` from the scan.

## Coverage of AC 2

- Cleared here: the 6 home-path hits in tests and 16 loopback or any-address hits in prose.
- Covered by st-6d03: the remaining 130 hits. Each is a loopback or any-address literal, or is in a board file under `stories/`. The full scan keeps printing them until st-6d03 is built and the vendored scanner copy here is refreshed.

## Steps

1. **Guard test, then clear the six test hits.** New `tests/test_identity_tree_hits_records.py`: (a) no tracked file outside `stories/` contains the Linux home prefix (fails first, listing the six files); (b) each of the six identity-safety assertions still rejects a bad home path. Then build the prefix from fragments with `+` in the six files.
2. **Reword prose where words read as well.** 13 docs lines (plan doc, walkthroughs 01, 02, 03, 23, 34, 67), one test comment (`tests/test_deploy_config.py`), two `scripts/db-up` lines (a comment and an error message). Left as literals: DSNs, commands a reader copies, env-file and output blocks, README sample output, deploy, `.github`, src, test fixtures and assertions.
3. **Walkthrough and records.** `docs/walkthroughs/87-identity-tree-hits.md` with the four H2 headings, counts by category in words, per-area reworded and left, the measured full-scan result (expected 130), what st-6d03 covers, and the refresh of the vendored copy that follows it. The records test pins the walkthrough and checks that every remaining hit is one st-6d03 covers. One sentence in walkthrough 86 and the comment in `.pre-commit-config.yaml` are updated; the `stories/` exclusion itself is unchanged.
4. **Final verify.** `uv run pytest -q`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/identity-scan.sh --branch`; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing.

## Not changed

No edit under `stories/`, to `scripts/identity-scan.sh`, to `scripts/scan-identity` or in `~/Documents/standards`. No patch in `docs/handoffs/`.

## Implementation Notes

- 2026-12-23T03:38:55.772Z: Decision by Jarrod, 2026-12-23: option (a). Clear the home-path hits, reword the loopback and any-address hits in docs, tests, README and scripts where meaning allows, and write a git format-patch to docs/handoffs/ that adds the loopback and any-address literals to the standards ignore list. Jarrod applies the patch; nothing is committed in the standards repo. Scan count at main d32f8d5 is still 152, 73 of them in board files.
- 2026-12-23T03:46:47.795Z: Decision by Jarrod, 2026-12-23, replacing the patch part of the earlier note: write no standards patch. Standards story st-6d03 (his 2026-12-09 decision, status todo) will match only private and tailnet address ranges and exclude board files, which covers every hit this story does not clear. This story clears the 6 home-path hits in tests, rewords loopback and any-address prose where it reads as well, and records that st-6d03 covers the rest.
- 2026-12-23T04:27:31.664Z: Build finished: 2008 passed, 1 skipped, lint and identity scans clean. Committed on story/st-ec2b as ef750d9. The full standards scan went from 152 hits to 130; every remaining hit is a loopback or any-address literal or is in a board file, which st-6d03 covers. Running story done.

## Questions

- 2026-12-18T05:28:11.431Z: The standards identity scanner (scripts/identity-scan.sh --all) reports 152 hits already in the tree: 114 loopback addresses, 14 any-address literals, 22 Linux home-directory prefixes and 2 macOS home-path placeholders; 73 of them are in board files under stories/, which only the story CLI may change. The identity gate in story done scans only lines a branch adds, and CI scans only pushed ranges, so nothing is failing now. Which option? (a) reword the hits in docs, tests, README and scripts where meaning allows and send a format-patch to docs/handoffs/ adding loopback and any-address to the standards ignore list for you to apply (recommended, with the home-path hits cleared); (b) record a repo exception in a decision for loopback, any-address and the board files, and clear only the home-path hits; (c) leave the tree as it is and record why.
