---
id: st-35df
title: Update the AGENTS.md board convention that calls the 2026-11-20 design the spec
type: chore
priority: P3
depends_on: []
discovered_from: st-32a0
touches: [AGENTS.md, tests/test_readme_links.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

Found in st-32a0 (walkthrough 71, Finding for a separate story). AGENTS.md Board conventions still says 'The design doc is the spec' and points at docs/plans/2026-11-20-bushfire-exposure-design.md. After st-32a0 the README and the design doc's own banner call that design the original plan of 2026-11-20, and docs/architecture.md describes the current state. st-32a0 limited its AGENTS.md edit to the Purpose paragraph and Locked decisions, so this line was left as it is. The new wording must keep the story-refs mapping (docs/plans/2026-11-20-story-refs.md) and say which document new stories are planned from.

## Acceptance Criteria

- [ ] AGENTS.md Board conventions no longer calls the 2026-11-20 design the spec; it names it the original plan and points to docs/architecture.md for the current state.
- [ ] A test in tests/test_readme_links.py or tests/test_architecture_doc.py asserts the phrase 'The design doc is the spec' is absent from AGENTS.md and that Board conventions links docs/architecture.md.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
