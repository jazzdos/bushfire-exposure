"""Tracked files outside the board hold no literal Linux home prefix (st-ec2b).

The hits left in the full identity scan are the ones the recorded choice
covers: loopback-address and any-address literals, and board files.
"""

import importlib
import re
import subprocess
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
# Built at runtime so this file stays clean under the identity scan.
HOME_PREFIX: Final = "/" + "home" + "/"
BAD_SAMPLE: Final = HOME_PREFIX + "alice"
LOCK_SUFFIXES: Final = (".lock", ".lockb")
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "87-identity-tree-hits.md"
WALKTHROUGH_NEEDLES: Final = (
    "loopback-address",
    "any-address",
    "home-prefix",
    "angle-bracket placeholder",
    "152",
    "SCRIPT_SHA256",
    "st-6d03",
    "tests/test_identity_tree_hits_records.py",
)
IPV4: Final = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
# The two addresses the recorded choice lets stay, built from fragments.
ALLOWED_MATCHES: Final = frozenset(
    {".".join(("127", "0", "0", "1")), ".".join(("0", "0", "0", "0"))}
)
ASSERT_HELPER_MODULES: Final = (
    "test_hotspots_fix_shipped_records",
    "test_hotspots_partition_failure_records",
    "test_old_pg_dir_records",
    "test_site_live_records",
)


def _scanned_files() -> list[str]:
    """Return tracked files, without the board, lock files and symlinks."""
    listing = subprocess.run(
        ["git", "ls-files", "-z"], cwd=ROOT, check=True, capture_output=True, text=True
    ).stdout
    return [
        name
        for name in listing.split("\0")
        if name
        and not name.startswith("stories/")
        and not name.endswith(LOCK_SUFFIXES)
        and Path(name).name != "package-lock.json"
        and not (ROOT / name).is_symlink()
    ]


def test_no_home_prefix_outside_the_board() -> None:
    needle = HOME_PREFIX.encode()
    hits = [name for name in _scanned_files() if needle in (ROOT / name).read_bytes()]
    assert hits == []


@pytest.mark.parametrize("module_name", ASSERT_HELPER_MODULES)
def test_record_guard_still_rejects_a_home_path(module_name: str) -> None:
    module = importlib.import_module(module_name)
    with pytest.raises(AssertionError):
        module._assert_identity_safe(BAD_SAMPLE)


def test_readme_guard_still_rejects_a_home_path(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = importlib.import_module("test_readme_links")
    monkeypatch.setattr(module, "_readme_text", lambda: BAD_SAMPLE)
    with pytest.raises(AssertionError):
        module.test_readme_is_identity_safe()


def test_adr_guard_still_rejects_a_home_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = importlib.import_module("test_adrs")
    bad_file = tmp_path / "bad.md"
    bad_file.write_text(BAD_SAMPLE, encoding="utf-8")
    monkeypatch.setattr(module, "_adr_path", lambda number: bad_file)
    monkeypatch.setattr(module, "WALKTHROUGH", bad_file)
    with pytest.raises(AssertionError):
        module.test_new_files_are_identity_safe()


def test_remaining_hits_are_covered_by_the_recorded_choice() -> None:
    result = subprocess.run(
        ["scripts/identity-scan.sh", "--all"],
        cwd=ROOT,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode in (0, 1), result.stderr
    hits = [line.split(":", 2) for line in result.stdout.splitlines()]
    other = [
        f"{path}:{number}:{match}"
        for path, number, match in hits
        if not path.startswith("stories/") and match not in ALLOWED_MATCHES
    ]
    assert other == []


def test_walkthrough_records_the_outcome() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 87 Identity tree hits\n")
    assert "\N{EM DASH}" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
    missing = [needle for needle in WALKTHROUGH_NEEDLES if needle not in text]
    assert missing == []
    assert IPV4.findall(text) == []
    assert HOME_PREFIX not in text
    assert "/" + "Users" + "/" not in text
