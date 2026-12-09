---
id: st-9797
title: Correct the check command docstring about Dagster reading exit codes 3 and 4
type: chore
priority: P3
depends_on: []
discovered_from: st-204e
touches: [src/fire_exposure/cli/check.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---

## Description

Found while writing docs/architecture.md (st-204e). The module docstring of src/fire_exposure/cli/check.py says exit code 4 (advisory-only) 'lets the Dagster sensor and daily job tell advisory-only from clean'. Dagster does not run the check CLI: src/fire_exposure/orchestration/asset_checks.py builds one asset check per checks.Check with AssetCheckSeverity ERROR (blocking) or WARN (advisory), so no Dagster code reads exit codes 3 or 4. The CLI exit codes are only seen by a person or script running fire-exposure check. This story corrects the docstring (and any other text that repeats the claim) to say how Dagster actually evaluates the checks; it changes no behaviour and keeps the exit codes as they are. If the planner finds a Dagster code path that does read the exit code, it parks with that finding instead.

## Acceptance Criteria

- [ ] src/fire_exposure/cli/check.py's docstring no longer claims Dagster reads exit codes 3 or 4
- [ ] and names asset_checks.py as how Dagster evaluates the same checks.
- [ ] grep -rn 'tell advisory-only from clean' src docs returns nothing
- [ ] and the exit-code values of the check command are unchanged (existing tests for them pass unmodified).
- [ ] No new or changed file contains an em dash; scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
