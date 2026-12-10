---
id: st-2826
title: Reword the AGENTS.md Purpose sentence that still calls the 2026-11-20 design the spec
type: chore
priority: P3
depends_on: []
discovered_from: st-35df
touches: [AGENTS.md, docs/walkthroughs/78-agents-purpose.md, tests/test_readme_links.py]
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

## Verified state (worktree .worktrees/st-2826, HEAD 1f79b8d)

- AGENTS.md lines 7-8 (Purpose) still read: "The spec is `docs/plans/2026-11-20-bushfire-exposure-design.md`. The current state is in docs/architecture.md; the design doc is the original plan." This is the only "The spec is" in AGENTS.md.
- tests/test_readme_links.py already has STALE_SPEC_PHRASE = "The design doc is the spec" (st-35df), `_section`, `_h2_headings`, `AGENTS`, `WALKTHROUGH_H2`, and `test_agents_lists_every_adr_and_points_at_architecture` (checks docs/architecture.md is in Purpose). No test pins the Purpose wording, so rewording breaks nothing.
- Walkthroughs on disk end at 76; 78 is free (77, 68, 73 reserved elsewhere). The template is docs/walkthroughs/76-agents-board-convention.md.

## Steps

1. RED: in tests/test_readme_links.py add the constant `STALE_PURPOSE_PHRASE: Final = "The spec is"` and `WALKTHROUGH_78: Final = ROOT / "docs" / "walkthroughs" / "78-agents-purpose.md"`. Add `test_agents_purpose_names_the_original_plan_and_architecture`. It reads AGENTS.md, takes `_section(text, "Purpose")`, and asserts: the section is non-empty; `STALE_PURPOSE_PHRASE` is absent; "original plan" is present; the path `docs/plans/2026-11-20-bushfire-exposure-design.md` is present, so the design doc stays reachable; `docs/architecture.md` is present. Add `test_walkthrough_78_is_complete_and_identity_safe`, mirroring the 71 test: file exists, `tuple(_h2_headings(text)) == WALKTHROUGH_H2`, no em dash, no /Users/, no 12-digit string, no non-127.0.0.1 IPv4, no email. Run `uv run pytest -q tests/test_readme_links.py` and confirm the two new tests fail.
2. GREEN: edit AGENTS.md Purpose. Replace the two sentences after "figures." with: "The original plan is `docs/plans/2026-11-20-bushfire-exposure-design.md`. The current state is in `docs/architecture.md`." Leave every other section untouched.
3. Add docs/walkthroughs/78-agents-purpose.md with exactly four H2 sections (What changed, Why, How to check, Likely questions). It mentions that walkthrough 76 recorded this leftover and that st-2826 closes it, and that the number is 78 because 77, 68 and 73 are held by other stories. Plain prose, no em dashes, no absolute home paths, no IPs or emails.
4. Run the per-task checks: `uv run pytest -q tests/test_readme_links.py`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`. The scan must print nothing. `scripts/scan-identity --history` also needs to print nothing, so run it in final verification after the orchestrator commits. The full `uv run pytest -q` runs once in final verification.

## What the tests prove

- `test_agents_purpose_names_the_original_plan_and_architecture`: Purpose no longer says "The spec is", calls the design the original plan, keeps the design doc path, and points to architecture.md.
- `test_walkthrough_78_is_complete_and_identity_safe`: the walkthrough has the four required headings and no identity or em-dash leaks.

## Implementation Notes

- 2026-12-10T20:49:36.961Z: Walkthrough number 78 reserved for this story (77 left for st-88bf, 68 for st-d91e, 73 for st-d8eb).
- 2026-12-10T21:29:20.583Z: Lease heartbeat: st-2826 work running in the orchestrator session.
- 2026-12-10T22:09:20.998Z: Lease heartbeat: st-2826 work running in the orchestrator session.
- 2026-12-10T22:31:34.407Z: Built by build-flow wf_130bae81-4ae, committed 95a7175. Final verification: 1752 passed, 1 skipped, 3 deselected; ruff check, ruff format --check and mypy clean. After the run the orchestrator replaced a literal em dash at tests/test_readme_links.py line 169 (from an earlier story) with the escape \u2014 so the changed file has none; tests/test_readme_links.py 17 passed and ruff clean after that edit. Both identity scans print nothing.
- 2026-12-10T22:49:21.493Z: Lease heartbeat: st-2826 work running in the orchestrator session.

## Questions
