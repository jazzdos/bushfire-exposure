---
id: st-8aca
title: Fix the three tests that fail only on the Linux CI runner
type: bug
priority: P1
depends_on: []
discovered_from: st-2b0c
touches: [tests/conftest.py, tests/test_publish.py, deploy/backup/restore-test.sh, docs/walkthroughs/88-ci-linux-fixes.md]
exclusive: false
created: 2026-12-17
updated: 2026-12-17
---

## Description

The GitHub Actions tests run 50018338494 on main 4e9ae7f (the 2026-12-17 push of 234 commits) failed with 3 failed and 1915 passed. origin had held only main up to 2026-11-21 (8cfd44b), so these tests had never run on the Linux runner. All three pass on macOS. Root causes, each reproduced on 2026-12-17:

1. tests/test_cli_hotspots.py::test_help_lists_options. typer/rich_utils.py (typer 0.29.2) forces Rich terminal output when GITHUB_ACTIONS is set, so the help text carries ANSI styling and the plain option names are not found. Reproduced locally with GITHUB_ACTIONS=true; setting _TYPER_FORCE_DISABLE_TERMINAL=1 as well makes it pass. Typer reads the variable at import, so tests/conftest.py must set it with os.environ.setdefault before anything imports typer.

2. tests/test_backup_prune.py::test_scripts_pass_shellcheck[restore-test.sh]. The runner's shellcheck is older than the local 0.11.0. The directive above finish() in deploy/backup/restore-test.sh disables only SC2329, the 0.11 code for a function invoked only from a trap; shellcheck 0.9.0 reports the same as SC2317 (17 info notices, lines 83 to 87 and on). Reproduced with the native koalaman/shellcheck:v0.9.0 image (exit 1); with the directive disabling SC2317,SC2329 both 0.9.0 and 0.11.0 exit 0. The change is a comment only; the installed copy on luminosity need not be reinstalled for it.

3. tests/test_publish.py::test_publish_is_byte_identical_and_replaces. It asserts the order of tmp_path.iterdir() as one then two; ext4 does not list names sorted (the runner returned two then one). Compare sorted names. The other iterdir asserts in that file compare a single name and are not order-dependent.

Fix only these three; no behaviour change. New lines must not contain dotted-quad addresses, home paths or email addresses (the identity gate from st-144d scans added lines). The walkthrough number is 88. After the merge the orchestrator pushes main and records the CI result in a story note.

## Acceptance Criteria

- [ ] tests/conftest.py sets _TYPER_FORCE_DISABLE_TERMINAL to 1 before typer is imported; GITHUB_ACTIONS=true uv run pytest -q tests/test_cli_hotspots.py passes
- [ ] test_publish_is_byte_identical_and_replaces compares sorted directory names so it does not depend on listing order
- [ ] The directive above finish() in deploy/backup/restore-test.sh disables SC2317 and SC2329 with its reason; shellcheck 0.9.0 (the koalaman/shellcheck:v0.9.0 image) and the local shellcheck both exit 0 on the script with -x -P SCRIPTDIR
- [ ] docs/walkthroughs/88-ci-linux-fixes.md has the four walkthrough H2 headings and states each root cause
- [ ] uv run pytest -q and the lint gate pass; scripts/scan-identity and scripts/scan-identity --history print nothing

## Implementation Plan

## Implementation Notes

## Questions
