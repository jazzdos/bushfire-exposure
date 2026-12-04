---
id: st-6527
title: Clear the scan-identity hit in st-445e's board note
type: chore
priority: P3
depends_on: []
discovered_from: st-0be7
touches: []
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

## Implementation Notes

- 2026-11-22T03:28:52.279Z: This story's own Description and Questions quote the container home-dir path, so scan-identity now also flags lines 17 and 30 of this file (four hits). The CLI cannot rewrite a description or a question, so whichever fix is chosen must cover this file as well as st-445e's note. Option (a) means hand-editing both files on main.
- 2026-11-22T23:47:37.894Z: 2026-11-23: scan-identity now prints 6 lines. The new one is stories/st-a4a6 line 187, where the evidence table that story done copied in quotes the grep pattern for home paths literally. It is the same pattern-literal class as the st-445e and st-6527 hits.
- 2026-12-04T12:52:59.324Z: Jarrod's answer, 2026-12-04: option (b), a narrow exception for container paths such as /home/app, so that a real home path (/home/<user>/ or /Users/<user>) is still reported. Context on 2026-12-04: scripts/scan-identity prints 8 lines. Six are harmless: /home/app in st-445e:54 and st-6527:17, and the scan's own patterns quoted as bare /home/ in st-6527:17, st-6527:33 and st-a4a6:187. Two are real home paths in done stories' plans (st-845d:43, st-ae73:32); the orchestrator removes those through story update --plan-file if the CLI allows it, otherwise Jarrod hand-edits them on main. They also remain in git history, which the going-public story (M7) must decide on. After the fix the scan must print nothing, and a test or fixture must show a real /home/<user>/ path is still reported.

## Questions

- 2026-11-22T02:24:31.577Z: The scan hit is in a done story's board note, which the CLI cannot rewrite. Which fix: (a) you hand-edit the st-445e note on main, (b) add a narrow scan allowlist entry for container paths like /home/app, or (c) make scan-identity skip stories/?
