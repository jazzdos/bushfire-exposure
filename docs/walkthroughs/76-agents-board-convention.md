# 76 AGENTS board convention

## What changed

- `AGENTS.md`: the first Board conventions bullet no longer says the design doc is the spec. It now says `docs/plans/2026-11-20-bushfire-exposure-design.md` is the original plan of 2026-11-20, that `docs/architecture.md` describes the current state and is the document new stories are planned from, and that the original plan is read only for the reasoning behind a locked decision. The pointer to `docs/plans/2026-11-20-story-refs.md` is kept as its own bullet.
- `tests/test_readme_links.py`: a new test, `test_agents_board_conventions_name_the_original_plan_and_architecture`, fails if the old phrase returns and checks the Board conventions section for the architecture document, the words original plan, the design doc path and the story refs map.
- No change to `src/`, `deploy/`, `infra/`, migrations or `docs/architecture.md`.
- The number is 76 because 72 and 74 are on main, 73 is held by st-d8eb and 75 by another story.

## Why

Walkthrough 71 (st-32a0) filed this as a finding. After that story the design doc is labelled the original plan in its own banner and in the README, so a bullet saying it is the spec contradicted both.

The Purpose paragraph still has the sentence 'The spec is `docs/plans/2026-11-20-bushfire-exposure-design.md`.' next to 'the design doc is the original plan'. It was left as st-32a0 wrote it because it is outside this story, and could be a follow-up.

## How to check

```
uv run pytest -q tests/test_readme_links.py
grep -n 'The design doc is the spec' AGENTS.md
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the tests all pass and the three other commands print nothing.

## Likely questions

- **Why keep the design doc at all?** It records the reasoning behind the ADRs and the README links to it.
- **Why does the test check the Board conventions section and not the whole file for `docs/architecture.md`?** The Purpose paragraph already mentions it, so a whole-file check would pass without the fix.
