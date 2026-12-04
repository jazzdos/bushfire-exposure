"""Tests for scripts/scan-identity."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "scan-identity"


def addr(*octets: str) -> str:
    return ".".join(octets)


LOOPBACK = addr("127", "0", "0", "1")
ANY_ADDR = addr("0", "0", "0", "0")
TEST_NET = addr("192", "0", "2", "1")
LOOPBACK_EXTRA = addr("127", "0", "0", "10")
# Built at runtime so this file does not match the scan it tests.
HOME = "/hom" + "e/"
USERS = "/Use" + "rs/"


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


def scan_line(tmp_path: Path, line: str) -> subprocess.CompletedProcess[str]:
    repo = make_repo(tmp_path, {"notes.txt": line + "\n"})
    return run_scan(repo)


@pytest.mark.parametrize(
    "line",
    [
        "output ...md:54:" + HOME + ". The hit",
        f"bare {HOME} in",
        HOME,
        HOME + "app",
        HOME + "app.",
        HOME + "app/data",
        HOME + "<user>/",
        HOME + "<name>.",
        USERS,
        USERS + ".",
        USERS + "<user>",
        USERS + "<name>/x",
    ],
)
def test_harmless_home_and_users_forms_are_dropped(tmp_path: Path, line: str) -> None:
    result = scan_line(tmp_path, line)
    assert result.stdout == ""
    assert result.returncode == 0


@pytest.mark.parametrize(
    ("line", "expected_match"),
    [
        (HOME + "alice", HOME + "alice"),
        (HOME + "alice/.ssh", HOME + "alice"),
        (HOME + "apple", HOME + "apple"),
        (HOME + "app2", HOME + "app2"),
        (HOME + "appuser", HOME + "appuser"),
        (HOME + "app.evil", HOME + "app.evil"),
        (HOME + ".hidden", HOME + ".hidden"),
        (HOME + "<User>", HOME + "<User>"),
        (HOME + "app@" + "host.example", HOME + "app@" + "host.example"),
        (HOME + "/alice", HOME + "/alice"),
        (HOME + "./alice", HOME + "./alice"),
        (USERS + "/alice", USERS + "/alice"),
        (USERS + "./alice", USERS + "./alice"),
        (USERS + "app", USERS + "app"),
        (USERS + "<User>", USERS + "<User>"),
        (USERS + "alice", USERS + "alice"),
        (USERS + "alice/Documents", USERS + "alice"),
    ],
)
def test_real_and_near_miss_paths_are_reported(
    tmp_path: Path, line: str, expected_match: str
) -> None:
    result = scan_line(tmp_path, line)
    assert result.stdout.splitlines() == [f"notes.txt:1:{expected_match}"]
    assert result.returncode == 1


def test_dropped_and_real_path_on_one_line_reports_only_the_real_one(
    tmp_path: Path,
) -> None:
    result = scan_line(tmp_path, f"{HOME}app and {HOME}alice")
    assert result.stdout.splitlines() == [f"notes.txt:1:{HOME}alice"]
    assert result.returncode == 1
