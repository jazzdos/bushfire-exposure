# 78 AGENTS Purpose wording

## What changed

- `AGENTS.md`: the Purpose paragraph no longer says 'The spec is' the design doc. The sentence now names `docs/plans/2026-11-20-bushfire-exposure-design.md` as the original plan, and a second sentence points to `docs/architecture.md` for the current state.
- `tests/test_readme_links.py`: two new tests. `test_agents_purpose_names_the_original_plan_and_architecture` fails if 'The spec is' returns to the Purpose section, and checks that the section holds the words original plan, the design doc path and `docs/architecture.md`. `test_walkthrough_78_is_complete_and_identity_safe` checks this file for the four H2 sections and for identity leaks.
- No change to `src/`, `deploy/`, `infra/`, migrations or `docs/architecture.md`.
- The number is 78 because 77, 68 and 73 are held by other stories.

## Why

Walkthrough 76 (st-35df) left the sentence 'The spec is `docs/plans/2026-11-20-bushfire-exposure-design.md`.' alone because it was out of scope, and recorded it as a possible follow-up. After st-32a0 and st-35df it contradicted the design doc banner, the README and the Board conventions bullet, which all call the design doc the original plan and `docs/architecture.md` the current state.

## How to check

```
uv run pytest -q tests/test_readme_links.py
grep -n 'The spec is' AGENTS.md
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the tests all pass and the three other commands print nothing.

## Likely questions

- **Why does the test check only the Purpose section?** The Board conventions section already has its own test. A whole-file check would pass while one section regressed and would not show which one.
- **Why does the design doc path stay in Purpose?** The file stays reachable from the first section a reader sees, and the README links to it.
