---
id: st-35df
title: Update the AGENTS.md board convention that calls the 2026-11-20 design the spec
type: chore
priority: P3
depends_on: []
discovered_from: st-32a0
touches: [AGENTS.md, docs/runbooks/restore-local.md, docs/walkthroughs/75-restore-live.md, docs/walkthroughs/76-agents-board-convention.md, stories/st-2826-reword-the-agents-md-purpose-sentence-th.md, stories/st-35df-update-the-agents-md-board-convention-th.md, stories/st-fbdf-establish-and-record-the-disaster-restor.md, tests/test_readme_links.py, tests/test_restore_live.py]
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

## Verified against the worktree (.worktrees/st-35df)

- AGENTS.md line 54, under `## Board conventions`, reads: "The design doc is the spec. `docs/plans/2026-11-20-story-refs.md` maps planning refs to story ids." It is the only occurrence of "The design doc is the spec" in a tracked file other than the walkthrough/story records that quote it (docs/walkthroughs/71-readme-refresh.md and stories/*.md, which must not be edited).
- The design doc already has the original-plan banner; docs/architecture.md exists; tests/test_readme_links.py already has a `_section(text, heading)` helper, an `AGENTS` constant and `test_agents_lists_every_adr_and_points_at_architecture`. The new test belongs in that file.
- Walkthrough numbering: 72 and 74 are on main, 73 is on st-d8eb, 75 (75-restore-live.md) is on another story branch. Use 76 for this story. Each story adds `docs/walkthroughs/NN-<slug>.md` with H2s What changed, Why, How to check, Likely questions (AGENTS.md convention; docs/walkthroughs/README.md).
- Gates: `uv run pytest -q`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity` and `scripts/scan-identity --history` must print nothing. No DB-marked test is touched, but the full pytest gate runs db tests, so Colima and `scripts/db-up` must be up.

## Steps

1. RED: in `tests/test_readme_links.py`, add `test_agents_board_conventions_name_the_original_plan_and_architecture` after `test_agents_lists_every_adr_and_points_at_architecture`. It reads AGENTS.md and asserts: (a) "The design doc is the spec" is not in the whole file; (b) the "Board conventions" section (via `_section`) contains `docs/architecture.md`, contains "original plan", contains `docs/plans/2026-11-20-bushfire-exposure-design.md`, and still contains `docs/plans/2026-11-20-story-refs.md`. Add a constant for the banned phrase if useful. Run `uv run pytest -q tests/test_readme_links.py` and confirm only the new test fails.
2. GREEN: in `AGENTS.md` replace the first Board conventions bullet with wording that (i) names `docs/plans/2026-11-20-bushfire-exposure-design.md` the original plan of 2026-11-20, (ii) points to `docs/architecture.md` for the current state and says new stories are planned from `docs/architecture.md` (reading the original plan only for the reasoning behind a locked decision), and (iii) keeps the story-refs mapping sentence. No em dashes, no personal paths. Leave the Purpose paragraph and every other bullet unchanged.
3. Add `docs/walkthroughs/76-agents-board-convention.md` with the four required H2 sections (What changed, Why, How to check, Likely questions), no em dashes, no /Users/ paths, no IPs or emails. Say the number is 76 because 72 and 74 are on main, 73 is held by st-d8eb and 75 by another story. Mention that the Purpose paragraph's leftover wording "The spec is ..." was left as st-32a0 wrote it and is out of scope (see the plan note below).
4. Verify: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history` (all silent/pass). Commit on story/st-35df.

## What each test proves

- `test_agents_board_conventions_name_the_original_plan_and_architecture` proves the old phrase is gone from AGENTS.md, that the Board conventions section itself (not just Purpose) names the design doc as the original plan, points at docs/architecture.md, and that the story-refs mapping survives. It fails before the AGENTS.md edit (phrase present, no architecture mention in that section) and passes after.
- Existing `test_agents_lists_every_adr_and_points_at_architecture` keeps guarding Purpose and Locked decisions, so the edit cannot regress st-32a0's work.

## Note for the reviewer

AGENTS.md Purpose still contains the sentence "The spec is `docs/plans/2026-11-20-bushfire-exposure-design.md`." directly before "the design doc is the original plan". The story scopes the change to Board conventions and the AC does not mention it, so the plan leaves it alone and records it in the walkthrough as a possible follow-up rather than widening scope.

## Implementation Notes

## Questions
