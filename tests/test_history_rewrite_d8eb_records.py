"""Records of the st-9c33 history rewrite: ops-log section, walkthrough 81."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "81-history-home-path-d8eb.md"
HEADING: Final = "## 2026-12-11 History rewritten to remove a home path"
PREVIOUS_HEADING: Final = "## 2026-12-08 Off-site sync added, not yet shipped"
OLD_MAIN: Final = "8385b2869ba2252b528793193493e4c917b417c1"
NEW_MAIN: Final = "bde52ff328bc2d1ccd383e478621a13136de3a5d"
TREE_ID: Final = "cf0ed3c1cdf3e7645dff1f876c2fb5dfb61ab2b7"
ORIGIN_MAIN: Final = "8cfd44bea18ddf6a7896c442c1738b3440d92f7a"
BUNDLE_NAME: Final = "pre-rewrite-all.bundle"
BUNDLE_SHA256: Final = (
    "b3a084a9e5b8fd79f0aae0341779a4bfe6373d22e29f146694f10275afff618d"
)
# The rewritten commits: (old id, new id, subject).
REWRITTEN: Final = (
    (
        "ff4ea26e5186535fb872ec5216d0438f8e76fa0c",
        "76f8b113f9ba2c0009cffaf5de0c8929796fd602",
        "story st-9fcb: board update",
    ),
    (
        "42d16f4c7df625224a69dd4599deb3089028624b",
        "32a4cbdc339b3f0414fe19a06e9048bec19e2aba",
        "story st-d8eb: Check the first-reported and latest views after a building"
        " version change",
    ),
    (
        OLD_MAIN,
        NEW_MAIN,
        "story st-d8eb: board update",
    ),
)
SECTION_NEEDLES: Final = (
    "git-filter-repo",
    "--replace-text",
    "--preserve-commit-hashes",
    "git update-ref",
    "scripts/scan-identity --history",
    "deploy/ship.sh",
    "fast-forward",
    "Nothing was pushed",
    ".worktrees/st-d8eb",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "scripts/scan-identity --history",
    "git merge-base --is-ancestor",
    "tests/test_history_rewrite_d8eb_records.py",
    TREE_ID,
)
WALKTHROUGH_HEADINGS: Final = (
    "## What changed",
    "## Why",
    "## How to check",
    "## Likely questions",
)
FORBIDDEN_STRINGS: Final = (
    "MAP_KEY=",
    "POSTGRES_PASSWORD=",
    "PGPASSWORD=",
    "SECRET_ACCESS_KEY=",
)
# Home-path prefixes are built at runtime so this file stays clean under scan-identity.
HOME_PREFIXES: Final = tuple("/" + name + "/" for name in ("Users", "home"))


def _ops_log_section(heading: str) -> str:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(heading + "\n") == 1, heading
    rest = text.split(heading + "\n", 1)[1]
    return re.split(r"^## ", rest, maxsplit=1, flags=re.MULTILINE)[0]


def _assert_identity_safe(text: str) -> None:
    assert "\u2014" not in text
    # A 12-digit run inside a longer hex commit id is not an account number.
    assert not re.search(r"(?<![0-9a-f])\d{12}(?![0-9a-f])", text)
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found
    for prefix in HOME_PREFIXES:
        assert prefix not in text, prefix
    assert "@" not in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
    for forbidden in FORBIDDEN_STRINGS:
        assert forbidden not in text, forbidden


def test_ops_log_has_the_heading_once_after_the_offsite_section() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(PREVIOUS_HEADING + "\n") < text.index(HEADING + "\n")


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_rewrite(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


@pytest.mark.parametrize(
    "value",
    (
        OLD_MAIN,
        NEW_MAIN,
        TREE_ID,
        ORIGIN_MAIN[:7],
        BUNDLE_NAME,
        BUNDLE_SHA256,
    ),
)
def test_ops_log_section_records_the_tips_tree_and_bundle(value: str) -> None:
    assert value in _ops_log_section(HEADING)


@pytest.mark.parametrize(("old", "new", "subject"), REWRITTEN)
def test_ops_log_section_maps_each_rewritten_commit(
    old: str, new: str, subject: str
) -> None:
    assert new != old
    assert len(old) == len(new) == 40
    section = _ops_log_section(HEADING)
    for quoted, replacement in ((old, new), (old[:7], new[:7])):
        rows = [
            line for line in section.splitlines() if line.startswith(f"| `{quoted}` |")
        ]
        assert len(rows) >= 1, quoted
        assert any(f"| `{replacement}` |" in row for row in rows), quoted
    full_rows = [
        line for line in section.splitlines() if line.startswith(f"| `{old}` |")
    ]
    assert any(subject in row for row in full_rows), old


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 81 History home path d8eb\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
