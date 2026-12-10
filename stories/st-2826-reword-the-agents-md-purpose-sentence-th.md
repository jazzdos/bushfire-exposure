---
id: st-2826
title: Reword the AGENTS.md Purpose sentence that still calls the 2026-11-20 design the spec
type: chore
priority: P3
depends_on: []
discovered_from: st-35df
touches: [AGENTS.md, tests/test_readme_links.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

Found while planning st-35df. AGENTS.md Purpose still says 'The spec is docs/plans/2026-11-20-bushfire-exposure-design.md.' directly before saying the design doc is the original plan. st-35df only changes the Board conventions bullet, so this sentence is out of its scope. After st-32a0 and st-35df, docs/architecture.md describes the current state and the 2026-11-20 design is the original plan, so the Purpose sentence contradicts both.

## Acceptance Criteria

- [ ] AGENTS.md no longer contains the sentence 'The spec is' naming docs/plans/2026-11-20-bushfire-exposure-design.md; Purpose names it the original plan and points to docs/architecture.md for the current state.
- [ ] A test in tests/test_readme_links.py asserts the phrase 'The spec is' is absent from AGENTS.md Purpose.
- [ ] docs/walkthroughs/NN-<slug>.md has the four walkthrough H2 headings; no new or changed file contains an em dash; scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
