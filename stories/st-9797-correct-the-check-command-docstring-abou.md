---
id: st-9797
title: Correct the check command docstring about Dagster reading exit codes 3 and 4
type: chore
priority: P3
depends_on: []
discovered_from: st-204e
touches: [AGENTS.md, docs/architecture.md, docs/runbooks/alerts.md, docs/runbooks/failed-partition.md, docs/runbooks/move-data-dir.md, docs/runbooks/restore-local.md, docs/runbooks/restore-offsite.md, docs/runbooks/rollback.md, docs/runbooks/rotate-key.md, docs/runbooks/ship.md, docs/walkthroughs/19-checks.md, docs/walkthroughs/67-runbooks.md, src/fire_exposure/checks.py, src/fire_exposure/cli/check.py, stories/st-6ad4-write-the-eight-operator-runbooks-and-th.md, stories/st-9797-correct-the-check-command-docstring-abou.md, stories/st-fbdf-establish-and-record-the-disaster-restor.md, tests/test_architecture_doc.py, tests/test_runbooks.py]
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

Verified in .worktrees/st-9797. No Dagster code path reads exit codes 3 or 4: grep for exit_code, returncode, subprocess and the check CLI in src/fire_exposure/orchestration finds nothing. asset_checks.py builds one asset check per checks.Check (ERROR severity and blocking=True for blocking checks, WARN for advisory) and calls the check runner directly. docs/walkthroughs/66-architecture.md item 9 already records this. So the story is implementable and does not park.

Text that repeats the false claim (found by grep 'advisory-only' / 'tell advisory'):
- src/fire_exposure/cli/check.py lines 6-7 (module docstring, the line the AC grep matches)
- src/fire_exposure/checks.py lines 19-20 ('later sensors and jobs tell advisory-only from clean')
- docs/walkthroughs/19-checks.md line 36 (Why bullet) and line 95 (Likely questions bullet); both contain 'tell advisory-only from clean' and so fail the AC grep over docs
- Left alone on purpose: docs/plans/2026-11-20-bushfire-exposure-design.md line 160 (dated design record; its deviation is already recorded in docs/walkthroughs/66-architecture.md item 9, and it does not contain the grep phrase).

Steps (docs/comment-only change, no behaviour change, so no new test; the existing tests are the regression proof):
1. Edit src/fire_exposure/cli/check.py module docstring. Replace the sentence 'Here it lets the Dagster sensor and daily job tell advisory-only from clean.' with text saying: here 4 lets a person or script running `fire-exposure check` tell advisory-only from clean; Dagster does not run this command or read its exit codes, and evaluates the same checks through the asset checks built in `fire_exposure/orchestration/asset_checks.py` (ERROR severity for blocking, WARN for advisory). Keep lines under the ruff line length, no em dash. Do not touch code.
2. Edit src/fire_exposure/checks.py module docstring: replace 'Here 4 lets later sensors and jobs tell advisory-only from clean.' with a sentence that 4 lets a person or script running `fire-exposure check` tell advisory-only from clean, and that Dagster evaluates the same checks through orchestration/asset_checks.py rather than reading exit codes. No em dash.
3. Edit docs/walkthroughs/19-checks.md line 36 and line 95 so they no longer say the S22 sensor / S30 job use the exit code. Line 36: replace the last sentence with: the exit code lets a person or script running `fire-exposure check` tell advisory-only from clean; Dagster does not read it and evaluates the checks through the asset checks in `orchestration/asset_checks.py`. Line 95: rewrite the 'Why exit 4?' answer the same way, keeping the rest of that bullet. Must not contain the exact phrase 'tell advisory-only from clean' and must not add an em dash. Keep the file's headings unchanged (test_walkthrough_has_required_headings_in_order checks them and the no-em-dash rule).
4. Verify: `grep -rn 'tell advisory-only from clean' src docs` prints nothing; added diff lines have no em dash; `git diff --stat` shows only the three files; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` (includes tests/test_checks.py CLI exit-code tests test_check_clean_data_exits_0, test_check_blocking_violation_exits_3, test_check_advisory_only_exits_4 and the walkthrough heading test, all unmodified); `uv run ruff check`, `uv run ruff format --check`, `uv run mypy` (the CI lint gate in .github/workflows/test.yml).

What the tests prove: the unmodified exit-code tests in tests/test_checks.py prove the exit values are unchanged; the walkthrough heading test proves the walkthrough structure and no-em-dash rule still hold; the grep proves the claim is gone.

## Implementation Notes

## Questions
