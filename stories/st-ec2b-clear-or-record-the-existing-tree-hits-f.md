---
id: st-ec2b
title: Clear or record the existing-tree hits from the standards identity scanner
type: chore
priority: P3
depends_on: [st-144d]
discovered_from: st-144d
touches: [docs/handoffs, docs/decisions, docs/walkthroughs/87-identity-tree-hits.md]
exclusive: false
created: 2026-12-17
updated: 2026-12-17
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

## Implementation Notes

## Questions
