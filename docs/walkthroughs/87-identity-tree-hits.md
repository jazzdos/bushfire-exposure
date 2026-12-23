# 87 Identity tree hits

## What changed

- Six test files (`tests/test_adrs.py`, `tests/test_readme_links.py` and the hotspots-fix, partition-failure, old-data-dir and site-live record tests) now build the Linux home prefix from fragments. They assert the same thing as before.
- Prose was reworded so it names the address by category: `docs/plans/2026-12-09-technical-docs-design.md` and walkthroughs 01, 02, 03, 23, 34 and 67.
- A comment in `tests/test_deploy_config.py`, and a comment and an error message in `scripts/db-up`, were reworded the same way.
- `tests/test_identity_tree_hits_records.py`: new. It checks that no tracked file outside `stories/` holds the Linux home prefix, that the reworked guards still reject a home path, that every full-scan hit outside `stories/` is a loopback-address or any-address literal, and that this note exists.
- Walkthrough 86 points here, and the comment on the hook exclusion in `.pre-commit-config.yaml` was updated. No setting changed.

Before this story the full scan reported 152 hits: 114 loopback-address literals, 14 any-address literals, 22 Linux home-prefix paths and 2 angle-bracket placeholders after the macOS users prefix.

It cleared 22 of them: 6 home-prefix hits in tests and 16 loopback-address and any-address hits reworded (docs 13, tests 1, scripts 2).

Loopback-address and any-address hits outside the board:

| Area | Reworded | Left |
| --- | --- | --- |
| `docs/` | 13 | 13 |
| `tests/` | 1 | 34 |
| `scripts/db-up` | 2 | 3 |
| `deploy/` | 0 | 3 |
| `.github/` | 0 | 2 |
| `README.md` | 0 | 1 |
| `src/` | 0 | 1 |
| Total | 16 | 57 |

The ones left carry meaning that words would lose. They are database connection strings (DSNs), port bindings and listen addresses, commands and settings a reader copies, quoted output, and test fixtures and assertions that compare against the address.

## Why

The rule bans personal emails, LAN and tailnet addresses, absolute home paths and ssh usernames. Loopback-address and any-address literals are none of these, so they are not identity data. Rewording them was worth doing only where the sentence reads as well without the literal.

Board files cannot be rewritten: the story CLI cannot change text on done stories and nobody edits `stories/` by hand. Their 18 home-path hits (16 home-prefix hits and the 2 placeholders) are bare prefixes, placeholders and the container path, with no real name. They can only be handled in the scanner.

Standards story st-6d03 already records Jarrod's decision to do both in the scanner: match only private and tailnet address ranges, and leave `stories/` out of the scan. This story therefore writes no standards patch.

## How to check

```
uv run pytest -q tests/test_identity_tree_hits_records.py
scripts/identity-scan.sh --all; echo $?
scripts/identity-scan.sh --branch; echo $?
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the tests pass, `--branch` exits 0 with no hits, and both `scripts/scan-identity` commands print nothing.

`--all` exits 1. Measured for this story on 2026-12-23 it reports 130 hits: 101 loopback-address literals, 11 any-address literals, 16 home-prefix paths and 2 angle-bracket placeholders. Of the 112 address hits, 55 are in board files and 57 are elsewhere. All 18 home-path hits are in board files. So every one of the 130 is either a loopback-address or any-address literal or in a board file. The board part of the count can grow as story notes are added.

## Likely questions

- **Why does the full scan still exit 1?** st-6d03 is not built. The story gate, the pre-commit hook and CI scan only added lines, so the hits already in the tree fail nothing. An edit to a line that holds one of these literals makes it an added line, so it is flagged until it is reworded or built from fragments.
- **What happens when st-6d03 is built?** The standards source of the script changes, so the byte-equality test in `tests/test_identity_gate.py` fails on lux until the vendored copy is refreshed. Run `cp ~/Documents/standards/scripts/identity-scan.sh scripts/identity-scan.sh`, set `SCRIPT_SHA256` in `tests/test_identity_gate.py` to the output of `shasum -a 256 scripts/identity-scan.sh`, and update the sentence in `AGENTS.md` that says the gate flags loopback and any-address literals.
- **Why is the pre-commit exclusion of `stories/` unchanged?** Board files still hold strings the current scanner flags, so without the exclusion a board-only commit by the story CLI could fail the hook.
- **Did any behaviour change?** No. The one change to program text is the wording of the message `scripts/db-up` prints when the database is not ready.
