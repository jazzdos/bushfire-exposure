"""scripts/db-up: restart-once wait loop, stub colima/docker/sleep on PATH."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Final

REPO: Final = Path(__file__).resolve().parent.parent
SCRIPT: Final = REPO / "scripts" / "db-up"
WALKTHROUGH: Final = REPO / "docs" / "walkthroughs" / "83-db-up-restart.md"

STUB_TRUE: Final = "#!/usr/bin/env bash\nexit 0\n"

STUB_DOCKER: Final = r"""#!/usr/bin/env bash
state="$STUB_STATE"
echo "$*" >> "$state/calls"
case "$1" in
  ps)
    if [ "$2" = "-q" ]; then
      if [ "$(cat "$state/running")" = "1" ]; then echo abc123; fi
    elif [ "$2" = "-aq" ]; then
      echo abc123
    fi
    exit 0
    ;;
  start)
    starts="$(cat "$state/starts")"
    starts=$((starts + 1))
    echo "$starts" > "$state/starts"
    if [ "$(cat "$state/mode")" = "crash" ] || [ "$starts" -lt 2 ]; then
      echo 0 > "$state/running"
      echo 139 > "$state/exitcode"
    else
      echo 1 > "$state/running"
    fi
    echo "$2"
    exit 0
    ;;
  exec)
    if [ "$(cat "$state/running")" = "1" ]; then
      fails="$(cat "$state/execfails")"
      if [ "$fails" -gt 0 ]; then
        echo $((fails - 1)) > "$state/execfails"
        exit 2
      fi
      exit 0
    fi
    exit 2
    ;;
  inspect)
    if [ "$3" = "{{.State.Running}}" ]; then
      if [ "$(cat "$state/running")" = "1" ]; then echo true; else echo false; fi
      exit 0
    fi
    if [ "$3" = "{{.State.ExitCode}}" ]; then
      cat "$state/exitcode"
      exit 0
    fi
    exit 1
    ;;
  logs)
    echo "stub log line 1"
    echo "stub log line 2"
    exit 0
    ;;
  *)
    echo "stub docker: unexpected subcommand $1" >&2
    exit 1
    ;;
esac
"""


def run_db_up(
    tmp_path: Path, *, is_running: bool, mode: str, exec_fails: int = 0
) -> subprocess.CompletedProcess[str]:
    """Run scripts/db-up against stub programs.

    mode "crash" makes every start exit 139; "recovers" crashes the first
    start and lets the second one run. exec_fails is how many pg_isready
    calls fail while the container is running (PostgreSQL still starting).
    """
    stub_dir = tmp_path / "stubs"
    state = tmp_path / "state"
    stub_dir.mkdir()
    state.mkdir()
    for name, text in (
        ("colima", STUB_TRUE),
        ("sleep", STUB_TRUE),
        ("docker", STUB_DOCKER),
    ):
        program = stub_dir / name
        program.write_text(text, encoding="utf-8")
        program.chmod(0o755)
    (state / "running").write_text(f"{int(is_running)}\n", encoding="utf-8")
    (state / "mode").write_text(f"{mode}\n", encoding="utf-8")
    (state / "starts").write_text("0\n", encoding="utf-8")
    (state / "execfails").write_text(f"{exec_fails}\n", encoding="utf-8")
    (state / "exitcode").write_text("0\n", encoding="utf-8")
    (state / "calls").write_text("", encoding="utf-8")
    env = {
        "PATH": f"{stub_dir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "STUB_STATE": str(state),
    }
    return subprocess.run(
        ["bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
        check=False,
    )


def start_calls(tmp_path: Path) -> list[str]:
    calls = (tmp_path / "state" / "calls").read_text(encoding="utf-8").splitlines()
    return [call for call in calls if call.startswith("start ")]


def test_db_up_with_ready_container_exits_zero_without_starting(
    tmp_path: Path,
) -> None:
    result = run_db_up(tmp_path, is_running=True, mode="recovers")
    assert result.returncode == 0, result.stderr
    assert start_calls(tmp_path) == []


def test_db_up_starts_an_exited_container_again_once_and_succeeds(
    tmp_path: Path,
) -> None:
    result = run_db_up(tmp_path, is_running=False, mode="recovers")
    assert result.returncode == 0, result.stderr
    assert len(start_calls(tmp_path)) == 2
    assert "exited" in result.stderr
    assert "starting it again" in result.stderr


def test_db_up_second_exit_stops_with_exit_code_and_log_lines(
    tmp_path: Path,
) -> None:
    result = run_db_up(tmp_path, is_running=False, mode="crash")
    assert result.returncode != 0
    assert len(start_calls(tmp_path)) == 2
    assert "139" in result.stderr
    assert "stub log line 1" in result.stderr
    assert "stub log line 2" in result.stderr
    assert "not ready after 120s" not in result.stderr


def test_db_up_running_but_not_yet_ready_container_waits_without_restart(
    tmp_path: Path,
) -> None:
    result = run_db_up(tmp_path, is_running=True, mode="recovers", exec_fails=3)
    assert result.returncode == 0, result.stderr
    assert start_calls(tmp_path) == []
    assert "exited" not in result.stderr


def test_db_up_running_container_that_never_becomes_ready_times_out(
    tmp_path: Path,
) -> None:
    result = run_db_up(tmp_path, is_running=True, mode="recovers", exec_fails=100000)
    assert result.returncode != 0
    assert start_calls(tmp_path) == []
    assert "not ready after 120s" in result.stderr
    assert "exited" not in result.stderr


def test_db_up_header_comment_says_rosetta_when_available_else_qemu() -> None:
    header: list[str] = []
    for line in SCRIPT.read_text(encoding="utf-8").splitlines():
        if line.startswith("set -euo pipefail"):
            break
        header.append(line.lstrip("# "))
    text = " ".join(header)
    assert "Rosetta" in text
    assert "QEMU" in text
    assert "when it is available" in text


def test_db_up_restart_walkthrough_has_the_four_sections_in_order() -> None:
    assert WALKTHROUGH.is_file()
    headings = [
        line
        for line in WALKTHROUGH.read_text(encoding="utf-8").splitlines()
        if line.startswith("## ")
    ]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
