"""Records of the st-5344 history rewrite: ops-log section, walkthrough 64."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "64-history-home-paths.md"
HEADING: Final = "## 2026-12-08 History rewritten to remove home paths"
PREVIOUS_HEADING: Final = (
    "## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded"
)
OLD_MAIN: Final = "a4a68c7177f6e6cb7cfd002d72c16dd4880f1ff3"
NEW_MAIN: Final = "51ec69c6945e8a37c16b0613f90f9ed49e24cfb7"
TREE_ID: Final = "b962cba340a5b2f02f965990a2dfe9b7cfb8ba81"
ORIGIN_MAIN: Final = "8cfd44bea18ddf6a7896c442c1738b3440d92f7a"
BUNDLE_NAME: Final = "pre-rewrite-all.bundle"
BUNDLE_SHA256: Final = (
    "6edb3e5756e1de82a20b4953812870c85c92e553013dd89531c767b2f8960586"
)
SHIPPED_OLD: Final = "b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3"
SHIPPED_NEW: Final = "3ff0f785c0d2cbcd071b455a82fb1d1f7a608a57"
# The six offending commits: (old id, new id, date, board file).
OFFENDING: Final = (
    (
        "e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8",
        "49695b79f37310671ae6fa5daf94bd4e6b98d37c",
        "2026-11-23",
        "st-06f9-build-the-static-heat-source-mask-from-d.md",
    ),
    (
        "8cc7c5c796a7ef94163ff0b4c2d013c5097a3d0a",
        "aa3a5104f218b09643d565522f126e7445f431e1",
        "2026-11-28",
        "st-ae73-ship-main-to-luminosity-before-the-first.md",
    ),
    (
        "c238c9939c5d918ade1321a5d7b5e4afb9b1b157",
        "67b0e72413f5c8c1d20287cdae2f0704a7d3085c",
        "2026-12-02",
        "st-845d-switch-the-exposure-building-count-to-th.md",
    ),
    (
        "85e85ebd0675a6a7b317815836537d5bb74bac0b",
        "ec325715e99849ba45f92b8b413c099315564621",
        "2026-12-02",
        "st-845d-switch-the-exposure-building-count-to-th.md",
    ),
    (
        "6d070698ae23648d11606a09768134a4bd296800",
        "07097cf350010152725d5622d2e9f62a526f6790",
        "2026-12-06",
        "st-bd54-publish-the-site-to-s3-after-each-daily.md",
    ),
    (
        "75ed2e2d7efc05f968a1ea30490aa6eb85f05294",
        "112ace955e2dbab73e6d0a174ff7f8b6d63f89f1",
        "2026-12-07",
        "st-550e-point-site-readers-to-emergency-wa-for-c.md",
    ),
)
# Every commit id quoted in tracked files on the old main that the rewrite renumbered:
# (quoted id, new id at the same length).
PAIRS: Final = (
    ("0902644", "5ff1e91"),
    ("20afff0", "8e92ffb"),
    ("21ac92a", "b5a2de3"),
    ("27b80a2", "c81fb81"),
    ("46802e7", "86ce0a2"),
    ("4bb236e", "a8194e4"),
    ("515445e", "e455237"),
    ("59bb6e8", "f3b6e22"),
    ("5a11dc5", "54774c3"),
    ("5a11dc5c", "54774c33"),
    (
        "5a11dc5c0c167a1a85089a05c02653423cf15cff",
        "54774c33645cabd3aed4e7a7c10ae1db7a945726",
    ),
    ("60e7819", "f9f13ee"),
    (
        "60e7819609e765b03bb158c07dcd76fd96feb963",
        "f9f13eec9a8ca31a0c866c7832297b7f22f10ce1",
    ),
    ("648e650", "0d7bba5"),
    ("669abdf", "a7db581"),
    ("68febdd", "34ef649"),
    ("6d07069", "07097cf"),
    (
        "6d070698ae23648d11606a09768134a4bd296800",
        "07097cf350010152725d5622d2e9f62a526f6790",
    ),
    ("6d09563", "f6cf7cc"),
    ("75ed2e2", "112ace9"),
    ("8009144", "b74b328"),
    ("85e85eb", "ec32571"),
    ("88f2cce", "aaf6a8b"),
    ("8bfc6c9", "38038cd"),
    ("8cc7c5c", "aa3a510"),
    ("9170c77", "324570a"),
    ("9c2631f", "5201acd"),
    ("b4332c4", "3ff0f78"),
    (
        "b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3",
        "3ff0f785c0d2cbcd071b455a82fb1d1f7a608a57",
    ),
    ("c1e3c74", "19fe8b3"),
    ("c238c99", "67b0e72"),
    ("c238c9939c5d", "67b0e72413f5"),
    (
        "c238c9939c5d918ade1321a5d7b5e4afb9b1b157",
        "67b0e72413f5c8c1d20287cdae2f0704a7d3085c",
    ),
    ("ce2b40f", "f6a270c"),
    ("d6e082b", "61455cc"),
    (
        "d6e082b9440b2154df65beaea72d49f9d61b0503",
        "61455ccbd4b7e9071da42a410e981d294ba4cd7c",
    ),
    ("d87ae8c", "c03bfdf"),
    ("e8d95bb", "49695b7"),
    ("e8d95bbe", "49695b79"),
    (
        "e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8",
        "49695b79f37310671ae6fa5daf94bd4e6b98d37c",
    ),
    ("ec6ca54", "5e37a6f"),
    ("ef87507", "b36d176"),
    ("fd323fa", "6144305"),
)
SECTION_NEEDLES: Final = (
    "option (a)",
    "git-filter-repo",
    "--replace-text",
    "--preserve-commit-hashes",
    "git update-ref",
    "scripts/scan-identity --history",
    "scripts/scan-history",
    "deploy/ship.sh",
    "fast-forward",
    "reflog",
    "Nothing was pushed",
    "### Acceptance criteria",
    "### Old-to-new commit ids",
    ".worktrees/st-<id>",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "scripts/scan-identity --history",
    "scripts/scan-history",
    "git merge-base --is-ancestor",
    "tests/test_history_rewrite_records.py",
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


def test_ops_log_has_the_heading_once_after_the_ship_section() -> None:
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
        SHIPPED_OLD,
        SHIPPED_NEW,
    ),
)
def test_ops_log_section_records_the_tips_tree_and_bundle(value: str) -> None:
    assert value in _ops_log_section(HEADING)


@pytest.mark.parametrize(("old", "new", "date", "file"), OFFENDING)
def test_ops_log_section_lists_each_offending_commit(
    old: str, new: str, date: str, file: str
) -> None:
    section = _ops_log_section(HEADING)
    assert new != old
    assert len(old) == len(new) == 40
    rows = [
        line
        for line in section.splitlines()
        if line.startswith("|") and old in line and date in line
    ]
    assert len(rows) == 1, old
    for part in (new, file):
        assert part in rows[0], (old, part)


@pytest.mark.parametrize(("quoted", "new"), PAIRS)
def test_ops_log_section_maps_every_quoted_id(quoted: str, new: str) -> None:
    assert len(quoted) == len(new)
    assert quoted != new
    section = _ops_log_section(HEADING)
    rows = [line for line in section.splitlines() if line.startswith(f"| `{quoted}` |")]
    assert rows, quoted
    assert any(f"| `{new}` |" in row for row in rows), (quoted, new)


def test_the_map_covers_the_shipped_and_the_offending_ids() -> None:
    quoted = {q for q, _ in PAIRS}
    assert SHIPPED_OLD in quoted
    for old, _, _, _ in OFFENDING:
        assert old[:7] in quoted


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 64 History home paths\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
