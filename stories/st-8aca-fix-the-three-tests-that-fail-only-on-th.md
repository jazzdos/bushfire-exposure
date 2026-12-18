---
id: st-8aca
title: Fix the three tests that fail only on the Linux CI runner
type: bug
priority: P1
depends_on: []
discovered_from: st-2b0c
touches: [deploy/backup/restore-test.sh, docs/walkthroughs/88-ci-linux-fixes.md, tests/conftest.py, tests/test_ci_linux_fixes.py, tests/test_publish.py]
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

Verified in the worktree .worktrees/st-8aca: tests/conftest.py has no typer import and no env setup (only os, psycopg, pytest); tests/test_publish.py line 964 is the order-dependent assert; deploy/backup/restore-test.sh line 81 holds `# shellcheck disable=SC2329  # runs via the EXIT trap`; docs/walkthroughs has 86 as the newest (no 88 yet; the H2 format is What changed, Why, How to check, Likely questions). All pointers hold; nothing is unimplementable.

1. tests/test_ci_linux_fixes.py (new, written first, RED). Static guards: (a) conftest source sets `_TYPER_FORCE_DISABLE_TERMINAL` via `os.environ.setdefault(..., "1")` before the first `import typer`/`fire_exposure` import (parse tests/conftest.py text, assert the setdefault line index precedes any import of typer/fire_exposure/psycopg-independent app code); (b) the line above `finish()` in deploy/backup/restore-test.sh is a shellcheck disable directive naming both SC2317 and SC2329; (c) docs/walkthroughs/88-ci-linux-fixes.md has the four H2 headings. These fail before the fixes.
2. tests/conftest.py: after the module docstring and `import os`, add `os.environ.setdefault("_TYPER_FORCE_DISABLE_TERMINAL", "1")` with a comment (typer 0.29 forces Rich output when GITHUB_ACTIONS is set and reads the variable at import, so ANSI styling splits option names in --help). Place it before any import that could pull in typer (conftest imports none today, but place it at the top for safety; ruff E402 is avoided by putting it after the stdlib imports but before third-party imports only if ruff allows, otherwise add a `# noqa: E402` on later imports). Proves: `GITHUB_ACTIONS=true uv run pytest -q tests/test_cli_hotspots.py` passes (was failing test_help_lists_options).
3. tests/test_publish.py line 964: change to `assert sorted(p.name for p in tmp_path.iterdir()) == ["one", "two"]`. Proves the assertion no longer depends on ext4 listing order. Leave the other single-name iterdir asserts.
4. deploy/backup/restore-test.sh line 81: change the directive to `# shellcheck disable=SC2317,SC2329  # runs via the EXIT trap (SC2317 on shellcheck 0.9, SC2329 on 0.11)`. Comment only. Verify with the native arm64 image: `docker run --rm --platform linux/arm64 -v "$PWD/deploy/backup":/mnt:ro koalaman/shellcheck:v0.9.0 -x -P SCRIPTDIR /mnt/restore-test.sh` (the mount must be under the home folder; Colima and fire-exposure-testdb are already running, do not restart them; pull with --platform linux/arm64, the amd64 image dies under QEMU) and local `shellcheck -x -P SCRIPTDIR deploy/backup/restore-test.sh`; both exit 0. tests/test_backup_prune.py::test_scripts_pass_shellcheck[restore-test.sh] still passes locally.
5. docs/walkthroughs/88-ci-linux-fixes.md (new): H2 sections What changed, Why, How to check, Likely questions. States each root cause: typer forcing Rich output under GITHUB_ACTIONS (fix _TYPER_FORCE_DISABLE_TERMINAL in conftest); shellcheck 0.9.0 reporting SC2317 where 0.11 reports SC2329; ext4 iterdir order not sorted (fix compare sorted names). Mention that origin held only main to 2026-11-21 so these tests had never run on Linux, the tests run 50018338494 on main 4e9ae7f, and that the orchestrator pushes main and records the CI result in a story note. No dotted-quad addresses, home paths or email addresses in any added line.
6. Gates: `uv run pytest -q` (db tests need Colima running and scripts/db-up already done; already up), `GITHUB_ACTIONS=true uv run pytest -q tests/test_cli_hotspots.py`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/identity-scan.sh --branch`, `scripts/scan-identity`, `scripts/scan-identity --history` (the last two print nothing).

## Implementation Notes

- 2026-12-17T10:07:56.568Z: How the shellcheck 0.9.0 check ran on 2026-12-17: docker run --rm -v <dir>:/mnt:ro koalaman/shellcheck:v0.9.0 -x -P SCRIPTDIR /mnt/restore-test.sh, using the native arm64 image (pull with --platform linux/arm64; the amd64 image is killed under QEMU with exit 137), and with <dir> under the home folder (the worktree's deploy/backup works) because Colima does not mount the scratchpad under /private/tmp (exit 2, file not found). Colima and fire-exposure-testdb are already running; do not restart them.
- 2026-12-17T11:30:19.024Z: CI after merge: main pushed 4e9ae7f..4797ffe on 2026-12-17 about 11:00Z. GitHub Actions tests run 50037164173 and identity-scan run 50037164202 (the first run of the new workflow) both completed with success on 4797ffe. The earlier failing run was 50018338494 on 4e9ae7f.

## Questions
