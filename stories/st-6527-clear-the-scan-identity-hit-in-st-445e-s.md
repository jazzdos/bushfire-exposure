---
id: st-6527
title: Clear the scan-identity hit in st-445e's board note
type: chore
priority: P3
depends_on: []
discovered_from: st-0be7
touches: [docs/walkthroughs/34-secret-scan.md, docs/walkthroughs/57-scan-identity-allowlist.md, scripts/scan-identity, tests/test_scan_identity.py]
exclusive: false
created: 2026-11-22
updated: 2026-12-04
parked_complexity: routine
---

## Description

scripts/scan-identity on main prints one line: stories/st-445e-build-the-code-image-with-gdal-and-osmiu.md:54:/home/. The hit is an Implementation Note written by an earlier orchestrator that quotes the dropped Dockerfile flag (--home-dir /home/app), a container path rather than a personal home path, but AGENTS.md says the scan must print nothing. The story CLI has no command that rewrites a note on a done story, and board files must not be hand-edited, so a worker cannot fix this alone. Options: (a) Jarrod hand-edits the note (for example to 'dropped the --home-dir flag') and commits on main; (b) the scan gains a narrow allowlist entry for container paths such as /home/app; (c) scan-identity skips stories/. Found while running st-0be7, whose build-flow implementer stopped on the hit.

## Acceptance Criteria

- [ ] scripts/scan-identity on main prints nothing and exits 0
- [ ] uv run pytest -q tests/test_scan_identity.py passes

## Implementation Plan

## Verified against the worktree (st-6527, base 515445e)

- `scripts/scan-identity` today greps tracked files with `grep -HnoE` and the alternation `/Users/[A-Za-z0-9._<>-]*|/hom[e]/|<ipv4>|<email>`. The home alternative matches only the prefix, so the scan cannot see what follows it. Two `drop` filters follow: one for the noreply addresses plus bare `/Users/` and `/Users/<name>`, one for the exact loopback and any-address literals.
- The scan prints 12 lines in the worktree and 12 in the root checkout, all under `stories/` (st-445e:54, st-6527 lines 17, 30, 34, st-a4a6:187). The two real-path hits mentioned in the story (st-845d, st-ae73) are already gone from the tracked files.
- `tests/test_scan_identity.py` has 5 tests, a `make_repo` helper (temporary git repo) and `run_scan`.
- The scan is described only in the script header, `docs/walkthroughs/34-secret-scan.md` line 21 (says it already drops the loopback and any-address literals) and `docs/walkthroughs/02-project-triad.md`. `AGENTS.md` and `README.md` only name the script and say it must print nothing, so they need no change.
- Next free walkthrough number is 57 (55 reserved for st-2bfd, 56 exists).
- A prototype of the change below was run in the scratchpad: both checkouts print nothing and exit 0, and a temporary repo with every kept and dropped form behaves as listed in step 3.

## Design

Capture the segment after the home prefix the same way the Users alternative does (the segment class also gets `@` so a trailing address is kept whole instead of being split off and lost). Then replace the Users-only drop with one filter, applied to the `file:line:match` output, that drops exactly these forms and nothing else:

1. Bare prefix: the Users prefix or the home prefix with nothing after it, or only full stops (scan output quoted before a sentence end, such as the prefix followed by a full stop).
2. A lower-case angle-bracket placeholder segment, `<user>`, `<name>`, any `<[a-z]+>`, optionally followed by sentence dots. This replaces the single `<name>` allowance and now covers both prefixes.
3. The container path: the home prefix followed by exactly `app`, optionally followed by sentence dots. Only for the home prefix, not Users.

Everything else is kept and reported: a real user name, near misses (a name that starts with `app` but is longer, `app` plus a digit, `app` plus a dot-suffix), an upper-case placeholder, a hidden-directory segment, and a line with both a dropped and a real path (only the real one is reported). The noreply-address drop and the loopback drop stay as they are. Fail-closed handling (set -euo pipefail, `drop`, xargs 255 mapping, exit 2) is untouched.

The new filter line, written with the home prefix as `/hom[e]/` so the script text itself does not match the scan:

```
  | drop 'users\.noreply\.github\.com$|:noreply@anthropic\.com$' \
  | drop ':(/Users/|/hom[e]/)(<[a-z]+>)?\.*$|:/hom[e]/app\.*$' \
  | drop ':(127\.0\.0\.1|0\.0\.0\.0)$')
```

and the grep alternation changes `/hom[e]/` to `/hom[e]/[A-Za-z0-9._<>@-]*`.

Trade-off to state in the walkthrough: any lower-case word in angle brackets counts as a placeholder, so a real name written in angle brackets would pass. Accepted because that form is never a real path.

## Steps

1. Test first, `tests/test_scan_identity.py`. Add module constants built at runtime so the tracked test file stays clean: `HOME = "/hom" + "e/"` and `USERS = "/Use" + "rs/"`. Add a helper that writes one `notes.txt` line into a temporary repo and runs the scan. Add:
   - `test_harmless_home_and_users_forms_are_dropped`, parametrized over lines built from these pieces: HOME alone; HOME followed by a full stop and prose; HOME in the middle of a sentence; HOME + `app`; HOME + `app.`; HOME + `app/data`; HOME + `<user>/`; HOME + `<name>.`; USERS alone; USERS + `.`; USERS + `<user>`; USERS + `<name>/x`. Asserts stdout is empty and return code 0. Proves the three harmless classes (bare, placeholder, container path) no longer fire and that scan output quoted before a full stop counts as bare.
   - `test_real_and_near_miss_paths_are_reported`, parametrized over (line, expected match): HOME + `alice` (expect `notes.txt:1:` plus that path); HOME + `alice/.ssh` (match stops at the slash, only the HOME + `alice` part); HOME + `apple`; HOME + `app2`; HOME + `appuser`; HOME + `app.evil`; HOME + `.hidden`; HOME + `<User>` (upper-case is not a placeholder); HOME + `app` immediately followed by `@` and a host name (kept whole, proving the address is not swallowed); USERS + `alice`; USERS + `alice/Documents`. Asserts stdout equals the single expected line and return code 1. Proves a real home path and each near miss are still reported.
   - `test_dropped_and_real_path_on_one_line_reports_only_the_real_one`: one line with HOME + `app` then HOME + `alice`; asserts exactly one output line for the real path, rc 1.
   Run `uv run pytest -q tests/test_scan_identity.py` and confirm the new cases fail for the right reason before editing the script (the old script reports the bare, placeholder and container forms, and does not report the matched segment for near misses).
2. Edit `scripts/scan-identity`: change the grep alternation and the two drop lines as in the Design section. Rewrite the header comment to list the filters the script applies, without writing a literal real-looking path: (a) the noreply addresses, (b) loopback and any-address literals, (c) bare home-directory and Users prefixes, (d) lower-case angle-bracket placeholders after either prefix, (e) the container path app under the home prefix (home prefix only), plus a sentence on trailing sentence dots and on everything else being reported. Keep the sentence that the home alternative is written with a one-character class so the script does not match itself. Do not use any line in the comment that the new scan would report.
3. Run `uv run pytest -q tests/test_scan_identity.py`: all 5 old tests and the new ones pass.
4. Docs. Create `docs/walkthroughs/57-scan-identity-allowlist.md` with H2 sections What changed, Why, How to check, Likely questions (see README in that directory for the style; sentences flat and factual). Update `docs/walkthroughs/34-secret-scan.md` line 21 so the sentence about what scan-identity drops names the new filters too (reference story st-6527 and walkthrough 57), keeping the other content. Do not touch `AGENTS.md` (it states only that the scan must print nothing, which stays true), `README.md`, or `~/Documents/standards`. Write only the dropped forms (bare prefix, the container path, angle-bracket placeholders) in these files and describe real-user examples in words, so the new files stay clean under the scan.
5. Gates in the worktree: `uv run pytest -q`, then `uv run ruff check && uv run ruff format --check && uv run mypy`. Fix any ruff format or mypy findings in the new test code.
6. Scan verification, read only. In the worktree: `bash scripts/scan-identity; echo rc=$?` must print nothing and `rc=0`. From the repo root with the shell there: `bash .worktrees/st-6527/scripts/scan-identity; echo rc=$?` must print nothing and `rc=0` (it scans the root checkout's working-tree board files, which hold the newer notes). Do not edit, stage or commit anything under `stories/` in either checkout, and do not commit anything (the orchestrator commits).

## What the tests prove

- Dropped-forms test: the exact hits seen on the board (bare prefix before a full stop, bare prefix in prose, the container path, placeholders for both prefixes) are silent, with exit 0.
- Reported-forms test: real names, near misses and an address that follows the container path are still reported, so the allowlist stays narrow.
- Mixed-line test: dropping one match does not hide a second match on the same line.
- Existing five tests: loopback and any-address handling and fail-closed behaviour are unchanged.

## Implementation Notes

- 2026-11-22T03:28:52.279Z: This story's own Description and Questions quote the container home-dir path, so scan-identity now also flags lines 17 and 30 of this file (four hits). The CLI cannot rewrite a description or a question, so whichever fix is chosen must cover this file as well as st-445e's note. Option (a) means hand-editing both files on main.
- 2026-11-22T23:47:37.894Z: 2026-11-23: scan-identity now prints 6 lines. The new one is stories/st-a4a6 line 187, where the evidence table that story done copied in quotes the grep pattern for home paths literally. It is the same pattern-literal class as the st-445e and st-6527 hits.
- 2026-12-04T12:52:59.324Z: Jarrod's answer, 2026-12-04: option (b), a narrow exception for container paths such as /home/app, so that a real home path (/home/<user>/ or /Users/<user>) is still reported. Context on 2026-12-04: scripts/scan-identity prints 8 lines. Six are harmless: /home/app in st-445e:54 and st-6527:17, and the scan's own patterns quoted as bare /home/ in st-6527:17, st-6527:33 and st-a4a6:187. Two are real home paths in done stories' plans (st-845d:43, st-ae73:32); the orchestrator removes those through story update --plan-file if the CLI allows it, otherwise Jarrod hand-edits them on main. They also remain in git history, which the going-public story (M7) must decide on. After the fix the scan must print nothing, and a test or fixture must show a real /home/<user>/ path is still reported.
- 2026-12-04T18:13:55.928Z: Lease heartbeat 1: planner or build-flow still running in this session.
- 2026-12-04T18:52:17.189Z: Build-flow done: 1180 passed, 1 skipped; lint clean; the new scan prints nothing in the worktree and the root checkout. Committed on story/st-6527; running story done.

## Questions

- 2026-11-22T02:24:31.577Z: The scan hit is in a done story's board note, which the CLI cannot rewrite. Which fix: (a) you hand-edit the st-445e note on main, (b) add a narrow scan allowlist entry for container paths like /home/app, or (c) make scan-identity skip stories/?
