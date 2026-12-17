# 88 CI Linux fixes

## What changed

- `tests/conftest.py`: sets `_TYPER_FORCE_DISABLE_TERMINAL=1` with `os.environ.setdefault` after the import block, before any test module imports typer.
- `tests/test_publish.py`: `test_publish_is_byte_identical_and_replaces` now compares `sorted` directory names. The other `iterdir` asserts in the file are unchanged.
- `deploy/backup/restore-test.sh`: the shellcheck directive above `finish()` now reads `SC2317,SC2329`. This is a comment change only.
- `tests/test_ci_linux_fixes.py`: new guards for the conftest setting, the typer runtime state, the shellcheck directive and this walkthrough.

## Why

GitHub Actions tests run 50018338494 on main 4e9ae7f failed 3 tests with 1915 passing. Origin held only main up to 2026-11-21, so these tests had never run on the Linux runner. All three pass on macOS.

- `test_help_lists_options`: `typer/rich_utils.py` (typer 0.29.2) forces Rich terminal output when `GITHUB_ACTIONS` is set. Help text then carries ANSI styling and the plain option names are not found. typer reads `_TYPER_FORCE_DISABLE_TERMINAL` at import, so conftest sets it with `os.environ.setdefault`. pytest imports conftest before any test module, so the variable is set before typer loads.
- shellcheck: the runner's shellcheck 0.9.0 reports SC2317 for a function invoked only from a trap, where 0.11.0 reports SC2329. The directive above `finish()` in `deploy/backup/restore-test.sh` now disables both. The change is a comment, so the installed copy on luminosity need not be reinstalled.
- `test_publish_is_byte_identical_and_replaces`: ext4 does not list directory names sorted, so the test now compares sorted names.

## How to check

```
GITHUB_ACTIONS=true uv run pytest -q tests/test_cli_hotspots.py
uv run pytest -q tests/test_publish.py tests/test_backup_prune.py
docker run --rm --platform linux/arm64 -v "$PWD/deploy/backup":/mnt:ro koalaman/shellcheck:v0.9.0 -x -P SCRIPTDIR /mnt/restore-test.sh
shellcheck -x -P SCRIPTDIR deploy/backup/restore-test.sh
```

Expected: the tests pass and both shellcheck commands exit 0.

## Likely questions

- **Why not reinstall the script on luminosity?** The change is a comment, so the installed script behaves the same.
- **Why were the other `iterdir` asserts left?** Each compares a single name, so they do not depend on listing order.
- **When is the CI result known?** The orchestrator pushes main after the merge and records the CI result in a story note.
