"""Static and runtime guards for the Linux-only CI fixes (story 88)."""

import os
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
TYPER_SETTING: Final = 'os.environ.setdefault("_TYPER_FORCE_DISABLE_TERMINAL", "1")'
IMPORT_PREFIXES: Final = (
    "import typer",
    "from typer",
    "import fire_exposure",
    "from fire_exposure",
)


def test_conftest_sets_typer_variable_before_importing_typer_or_package() -> None:
    conftest_text = (ROOT / "tests" / "conftest.py").read_text()
    lines = [line.strip() for line in conftest_text.splitlines()]
    assert TYPER_SETTING in lines
    earlier_lines = lines[: lines.index(TYPER_SETTING)]
    assert not [line for line in earlier_lines if line.startswith(IMPORT_PREFIXES)]


def test_typer_does_not_force_terminal_output_under_pytest() -> None:
    import typer.rich_utils

    assert os.environ.get("_TYPER_FORCE_DISABLE_TERMINAL") == "1"
    assert typer.rich_utils.FORCE_TERMINAL is not True


def test_restore_test_shellcheck_directive_disables_both_trap_function_codes() -> None:
    lines = (ROOT / "deploy" / "backup" / "restore-test.sh").read_text().splitlines()
    directive = lines[lines.index("finish() {") - 1]
    assert directive.startswith("# shellcheck disable=")
    assert "SC2317" in directive
    assert "SC2329" in directive


@pytest.mark.parametrize(
    "heading",
    ["## What changed", "## Why", "## How to check", "## Likely questions"],
)
def test_walkthrough_contains_required_heading(heading: str) -> None:
    text = (ROOT / "docs" / "walkthroughs" / "88-ci-linux-fixes.md").read_text()
    assert heading in text.splitlines()
