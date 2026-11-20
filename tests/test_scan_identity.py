"""Tests for scripts/scan-identity."""

import subprocess
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scan-identity"


def addr(*octets: str) -> str:
    return ".".join(octets)


LOOPBACK = addr("127", "0", "0", "1")
ANY_ADDR = addr("0", "0", "0", "0")
TEST_NET = addr("192", "0", "2", "1")
LOOPBACK_EXTRA = addr("127", "0", "0", "10")


def make_repo(root: Path, files: dict[str, str]) -> Path:
    repo = root / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    for name, text in files.items():
        (repo / name).write_text(text)
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "-q",
            "-m",
            "t",
        ],
        cwd=repo,
        check=True,
    )
    return repo


def run_scan(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT)], cwd=repo, capture_output=True, text=True
    )


def test_clean_repo_prints_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"notes.txt": "plain text only\n"})
    result = run_scan(repo)
    assert result.returncode == 0
    assert result.stdout == ""


def test_allowlist_drops_only_loopback_and_any_address(tmp_path: Path) -> None:
    repo = make_repo(
        tmp_path,
        {"hosts.txt": f"{LOOPBACK}\n{ANY_ADDR}\n{TEST_NET}\n"},
    )
    result = run_scan(repo)
    assert result.stdout.splitlines() == [f"hosts.txt:3:{TEST_NET}"]
    assert result.returncode == 1


def test_loopback_with_extra_digit_is_not_allowlisted(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"hosts.txt": f"{LOOPBACK_EXTRA}\n"})
    result = run_scan(repo)
    assert LOOPBACK_EXTRA in result.stdout
    assert result.returncode == 1


def test_fails_closed_outside_a_git_repo(tmp_path: Path) -> None:
    result = subprocess.run(
        ["bash", str(SCRIPT)], cwd=tmp_path, capture_output=True, text=True
    )
    assert result.returncode == 2


def test_fails_closed_when_a_tracked_file_is_missing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n", "b.txt": "plain\n"})
    (repo / "b.txt").unlink()
    result = run_scan(repo)
    assert result.returncode == 2
