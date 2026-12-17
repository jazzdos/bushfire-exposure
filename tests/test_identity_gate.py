"""Static guards for the identity gate adopted from STANDARDS section 5.

The gate has four parts: a story gate named identity, a per-commit pre-commit
hook, a GitHub Actions job, and a byte-identical copy of the standards script.
These tests pin each part so none drifts quietly.
"""

import hashlib
import json
import os
import stat
from pathlib import Path
from typing import Any, Final

import pytest

# PyYAML is importable as a transitive dependency of the pre-commit dev
# dependency; it is not declared directly.
import yaml

ROOT: Final = Path(__file__).resolve().parents[1]
CONFIG: Final = ROOT / ".agents" / "shousper-stories" / "config.json"
PRE_COMMIT: Final = ROOT / ".pre-commit-config.yaml"
SCRIPT: Final = ROOT / "scripts" / "identity-scan.sh"
WORKFLOW: Final = ROOT / ".github" / "workflows" / "identity-scan.yml"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "86-identity-gate.md"

STANDARDS: Final = Path.home() / "Documents" / "standards"
STANDARDS_SCRIPT: Final = STANDARDS / "scripts" / "identity-scan.sh"
STANDARDS_WORKFLOW: Final = STANDARDS / "scripts" / "ci" / "identity-scan.workflow.yml"

# Update this constant whenever scripts/identity-scan.sh is re-vendored from
# the standards copy.
SCRIPT_SHA256: Final = (
    "2a062e450751d788134b6e18bf07dd403b21393436a7e6fc0db7ec37a9fa09d3"
)

HOOK_ENTRY: Final = (
    "bash -c '\"$HOME/Documents/standards/scripts/identity-scan.sh\" --staged'"
)
GATED_TYPES: Final = ("feature", "bug", "chore", "task", "spike")


def _config() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CONFIG.read_text(encoding="utf-8"))
    return data


def _pre_commit_repos() -> list[dict[str, Any]]:
    loaded = yaml.safe_load(PRE_COMMIT.read_text(encoding="utf-8"))
    repos: list[dict[str, Any]] = loaded["repos"]
    return repos


def test_identity_gate_runs_the_branch_scan() -> None:
    assert _config()["gates"]["identity"] == {
        "kind": "command",
        "run": "scripts/identity-scan.sh --branch",
    }


@pytest.mark.parametrize("story_type", GATED_TYPES)
def test_type_defaults_list_identity_between_test_and_lint(story_type: str) -> None:
    assert _config()["defaults"][story_type] == ["test", "identity", "lint"]


def test_test_and_lint_gates_are_unchanged() -> None:
    gates = _config()["gates"]
    assert gates["test"]["run"] == "uv run pytest -q"
    assert gates["lint"]["run"] == (
        "uv run ruff check && uv run ruff format --check && uv run mypy"
    )


def test_pre_commit_has_the_local_identity_scan_hook() -> None:
    hooks = [
        hook
        for repo in _pre_commit_repos()
        if repo["repo"] == "local"
        for hook in repo["hooks"]
        if hook["id"] == "identity-scan"
    ]
    assert len(hooks) == 1
    hook = hooks[0]
    assert hook["name"] == "identity-scan"
    assert hook["language"] == "system"
    assert hook["pass_filenames"] is False
    assert hook["exclude"] == "^stories/"
    assert hook["entry"] == HOOK_ENTRY


def test_pre_commit_keeps_the_gitleaks_hook() -> None:
    hooks = [
        hook
        for repo in _pre_commit_repos()
        if repo["repo"] != "local"
        for hook in repo["hooks"]
        if hook["id"] == "gitleaks-system"
    ]
    assert len(hooks) == 1
    assert hooks[0]["pass_filenames"] is False


def test_workflow_has_the_identity_scan_job_with_full_history() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")
    loaded = yaml.safe_load(text)
    assert loaded["name"] == "identity-scan"
    assert "identity-scan" in loaded["jobs"]
    assert "scripts/identity-scan.sh --range" in text
    assert '--commit "$SHA"' in text
    checkouts = [
        step
        for step in loaded["jobs"]["identity-scan"]["steps"]
        if str(step.get("uses", "")).startswith("actions/checkout")
    ]
    assert len(checkouts) == 1
    assert checkouts[0]["with"]["fetch-depth"] == 0


def test_script_is_owner_executable_and_matches_the_pinned_hash() -> None:
    assert os.stat(SCRIPT).st_mode & stat.S_IXUSR
    assert hashlib.sha256(SCRIPT.read_bytes()).hexdigest() == SCRIPT_SHA256


@pytest.mark.skipif(
    not (STANDARDS_SCRIPT.exists() and STANDARDS_WORKFLOW.exists()),
    reason="standards repo files are not present on this machine",
)
def test_vendored_files_are_byte_equal_to_the_standards_copies() -> None:
    assert SCRIPT.read_bytes() == STANDARDS_SCRIPT.read_bytes()
    assert WORKFLOW.read_bytes() == STANDARDS_WORKFLOW.read_bytes()


def test_walkthrough_has_required_headings_in_order() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 86 Identity gate\n")
    assert "\N{EM DASH}" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
