"""Tests for scripts/scan-history, with a stub gitleaks on PATH."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
# Built at runtime so this file does not match the scan it tests.
HOME = "/hom" + "e/"


def git(repo: Path, *args: str) -> None:
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t",
            "-c",
            "commit.gpgsign=false",
            *args,
        ],
        cwd=repo,
        check=True,
        capture_output=True,
    )


def commit(repo: Path, name: str, text: str) -> None:
    (repo / name).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "t")


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """A repo with the two scripts and a dummy gitleaks config, left untracked."""
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    git(root, "init", "-q")
    commit(root, "notes.txt", "plain\n")
    for name in ("scan-history", "scan-identity"):
        shutil.copy2(SCRIPTS / name, root / "scripts" / name)
    (root / ".gitleaks.toml").write_text("title = 'dummy'\n")
    return root


def stub_gitleaks(tmp_path: Path, exit_code: int) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "gitleaks"
    stub.write_text(
        '#!/bin/sh\nif [ "$1" = version ]; then echo 8.0.0; exit 0; fi\n'
        f"exit {exit_code}\n"
    )
    stub.chmod(0o755)
    return bin_dir


def run_history(repo: Path, path: str) -> subprocess.CompletedProcess[str]:
    env = {**os.environ, "PATH": path}
    return subprocess.run(
        ["bash", str(repo / "scripts" / "scan-history")],
        cwd=repo,
        capture_output=True,
        text=True,
        env=env,
    )


def with_stub(tmp_path: Path, exit_code: int) -> str:
    return f"{stub_gitleaks(tmp_path, exit_code)}{os.pathsep}{os.environ['PATH']}"


def test_clean_history_passes(tmp_path: Path, repo: Path) -> None:
    result = run_history(repo, with_stub(tmp_path, 0))
    assert result.returncode == 0
    assert "scan-history: gitleaks clean" in result.stderr
    assert "scan-history: scan-identity clean" in result.stderr
    assert "scan-history: scan-identity (history) clean" in result.stderr


def test_history_only_hit_fails_with_a_clean_tree(tmp_path: Path, repo: Path) -> None:
    commit(repo, "notes.txt", f"plain\n{HOME}alice\n")
    commit(repo, "notes.txt", "plain\n")
    result = run_history(repo, with_stub(tmp_path, 0))
    assert result.returncode == 1
    assert "scan-history: gitleaks clean" in result.stderr
    assert "scan-history: scan-identity clean" in result.stderr
    assert "scan-history: scan-identity (history) FAILED" in result.stderr
    assert f"notes.txt:{HOME}alice" in result.stdout


def test_tree_hit_fails_the_tree_part(tmp_path: Path, repo: Path) -> None:
    commit(repo, "notes.txt", f"plain\n{HOME}alice\n")
    result = run_history(repo, with_stub(tmp_path, 0))
    assert result.returncode == 1
    assert "scan-history: scan-identity FAILED" in result.stderr


def test_failing_gitleaks_fails(tmp_path: Path, repo: Path) -> None:
    result = run_history(repo, with_stub(tmp_path, 1))
    assert result.returncode == 1
    assert "scan-history: gitleaks FAILED" in result.stderr
    assert "scan-history: scan-identity (history) clean" in result.stderr


def test_missing_gitleaks_is_exit_2(tmp_path: Path, repo: Path) -> None:
    tools = tmp_path / "tools"
    tools.mkdir()
    for name in (
        "bash",
        "git",
        "grep",
        "awk",
        "sed",
        "mktemp",
        "rm",
        "xargs",
        "cat",
        "dirname",
        "env",
    ):
        found = shutil.which(name)
        assert found is not None, name
        (tools / name).symlink_to(found)
    result = run_history(repo, str(tools))
    assert result.returncode == 2
    assert "gitleaks not found" in result.stderr
