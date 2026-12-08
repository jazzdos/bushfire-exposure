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


# --- history mode ---------------------------------------------------------


def git(repo: Path, *args: str) -> str:
    result = subprocess.run(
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
        text=True,
    )
    return result.stdout.strip()


def commit_files(repo: Path, files: dict[str, str | None], message: str = "t") -> str:
    """Write (or delete, for None) files, commit, and return the new sha."""
    for name, text in files.items():
        path = repo / name
        if text is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    return git(repo, "rev-parse", "HEAD")


def run_history(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), "--history"], cwd=repo, capture_output=True, text=True
    )


def test_history_clean_repo_prints_nothing(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"notes.txt": "plain text only\n"})
    commit_files(repo, {"more.txt": "also plain\n"})
    result = run_history(repo)
    assert result.stdout == ""
    assert result.returncode == 0


def test_history_reports_a_path_added_then_removed(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"notes.txt": "plain\n"})
    first = commit_files(repo, {"notes.txt": f"plain\n{HOME}alice\nmore\n"})
    commit_files(repo, {"notes.txt": "plain\nmore\n"})
    tree = run_scan(repo)
    assert tree.stdout == ""
    assert tree.returncode == 0
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{first}:notes.txt:{HOME}alice"]
    assert result.returncode == 1


def test_history_does_not_rereport_context_or_removed_lines(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    first = commit_files(repo, {"a.txt": f"{HOME}alice\nplain\n"})
    commit_files(repo, {"a.txt": f"{HOME}alice\nplain\nnext\n"})
    commit_files(repo, {"a.txt": "plain\nnext\n"})
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{first}:a.txt:{HOME}alice"]


def test_history_reports_a_branch_that_is_not_checked_out(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    git(repo, "checkout", "-q", "-b", "side")
    sha = commit_files(repo, {"b.txt": f"{USERS}alice\n"})
    git(repo, "checkout", "-q", "-")
    assert run_scan(repo).returncode == 0
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:b.txt:{USERS}alice"]
    assert result.returncode == 1


def test_history_reports_a_commit_message(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    sha = commit_files(repo, {}, f"fix the thing\n\nsee {HOME}alice/work for it\n")
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:commit-message:{HOME}alice"]
    assert result.returncode == 1


def test_history_reports_an_evil_merge(tmp_path: Path) -> None:
    body = "".join(f"line {n}\n" for n in range(1, 21))
    repo = make_repo(tmp_path, {"f.txt": body})
    base = git(repo, "branch", "--show-current")
    git(repo, "checkout", "-q", "-b", "side")
    commit_files(repo, {"f.txt": body.replace("line 18\n", "line 18 side\n")})
    git(repo, "checkout", "-q", base)
    commit_files(repo, {"f.txt": body.replace("line 2\n", "line 2 main\n")})
    git(repo, "merge", "-q", "--no-ff", "--no-commit", "side")
    merged = (repo / "f.txt").read_text()
    (repo / "f.txt").write_text(merged + f"{HOME}alice\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "merge side")
    merge_sha = git(repo, "rev-parse", "HEAD")
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{merge_sha}:f.txt:{HOME}alice"]
    assert result.returncode == 1


def test_history_reports_a_merged_branch_hit_once(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"f.txt": "plain\n", "g.txt": "plain\n"})
    base = git(repo, "branch", "--show-current")
    git(repo, "checkout", "-q", "-b", "side")
    side = commit_files(repo, {"g.txt": f"plain\n{HOME}alice\n"})
    git(repo, "checkout", "-q", base)
    commit_files(repo, {"f.txt": "plain main\n"})
    git(repo, "merge", "-q", "--no-ff", "-m", "merge side", "side")
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{side}:g.txt:{HOME}alice"]


def test_history_reports_a_hit_in_a_root_commit(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    sha = commit_files(repo, {"a.txt": f"{USERS}alice\n"})
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:a.txt:{USERS}alice"]


def test_history_added_line_starting_with_plus_plus_is_scanned(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    sha = commit_files(repo, {"a.txt": f"plain\n++ {HOME}alice\n-- x\n"})
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:a.txt:{HOME}alice"]


def test_history_path_with_a_space_is_labelled_whole(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    sha = commit_files(repo, {"my notes.txt": f"{HOME}alice\n"})
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:my notes.txt:{HOME}alice"]


@pytest.mark.parametrize(
    "line",
    [
        HOME,
        HOME + "app",
        HOME + "app/data",
        HOME + "<user>/",
        USERS + "<name>/x",
        USERS,
        LOOPBACK,
        ANY_ADDR,
    ],
)
def test_history_drops_the_harmless_forms(tmp_path: Path, line: str) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    commit_files(repo, {"a.txt": f"plain\n{line}\n"})
    result = run_history(repo)
    assert result.stdout == ""
    assert result.returncode == 0


@pytest.mark.parametrize(
    "message",
    [
        "t\n\nCo-Authored-By: Claude <noreply@anthropic.com>\n",
        "t\n\nCo-Authored-By: x <1+x@users.noreply.github.com>\n",
    ],
)
def test_history_drops_harmless_messages(tmp_path: Path, message: str) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    commit_files(repo, {}, message)
    result = run_history(repo)
    assert result.stdout == ""
    assert result.returncode == 0


@pytest.mark.parametrize(
    "name", ["uv.lock", "package-lock.json", "web/bun.lockb", "web/package-lock.json"]
)
def test_history_ignores_lock_files(tmp_path: Path, name: str) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    commit_files(repo, {name: f"host {TEST_NET}\n"})
    result = run_history(repo)
    assert result.stdout == ""
    assert result.returncode == 0


def test_history_does_not_ignore_a_lookalike_lock_name(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    sha = commit_files(repo, {"uv.lock.txt": f"host {TEST_NET}\n"})
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:uv.lock.txt:{TEST_NET}"]


def test_history_reports_a_near_miss(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    sha = commit_files(repo, {"a.txt": f"{HOME}app2\n"})
    result = run_history(repo)
    assert result.stdout.splitlines() == [f"{sha}:a.txt:{HOME}app2"]
    assert result.returncode == 1


def test_history_fails_closed_outside_a_git_repo(tmp_path: Path) -> None:
    result = run_history(tmp_path)
    assert result.returncode == 2


def test_unknown_argument_is_a_usage_error(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, {"a.txt": "plain\n"})
    result = subprocess.run(
        ["bash", str(SCRIPT), "--bogus"], cwd=repo, capture_output=True, text=True
    )
    assert result.returncode == 2
    assert result.stderr.strip() == "usage: scan-identity [--history]"
    assert result.stdout == ""
