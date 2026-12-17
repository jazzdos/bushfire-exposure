"""Records of the off-site sync ship, first copy and restore (st-191c)."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "82-offsite-shipped.md"
HEADING: Final = (
    "## 2026-12-17 Off-site sync shipped, first copy confirmed and restored"
)
PREVIOUS_HEADING: Final = "## 2026-12-08 Off-site sync added, not yet shipped"
SHIPPED_SHA: Final = "28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece"
DUMP_SHA256: Final = "ad5c39d36b2fa6884dba738b7fe2700b71139a36ea6a8eca65fcd7a01f37ca27"
SECTION_NEEDLES: Final = (
    SHIPPED_SHA,
    DUMP_SHA256,
    "deploy/ship.sh",
    "--dry-run",
    "deploy/backup/install.sh",
    "fire-exposure-offsite.timer",
    "fire-exposure offsite-sync",
    "jazzdos-fire-exposure-backup",
    "fire-exposure-tf",
    "restore-test.sh",
    "sidecar",
    "BACKUP_AWS_ACCESS_KEY_ID",
    "BACKUP_AWS_SECRET_ACCESS_KEY",
    "### Acceptance criteria",
    "no manual",
    "curated/pgdump/2026-12-09.dump",
    "2980 objects",
    "2858 would be uploaded, 0 already present",
    "2858 uploaded, 0 already present",
    "0 uploaded, 2858 already present",
    "122 uploaded, 2856 already present",
    "PASS dump 2026-12-09.dump, basis sidecar, 10 tables",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "deploy/backup/install.sh",
    "deploy/backup/restore-test.sh",
    "deploy/ship.sh",
    "37-offsite.md",
    "jazzdos-fire-exposure-backup",
    "tests/test_offsite_shipped_records.py",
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
LEAK_MARKERS: Final = ("X-Amz", "Signature=", "AKIA")
# Home-path prefixes are built at runtime so this file stays clean under scan-identity.
HOME_PREFIXES: Final = tuple("/" + name + "/" for name in ("Users", "home"))


def _ops_log_section(heading: str) -> str:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(heading + "\n") == 1, heading
    rest = text.split(heading + "\n", 1)[1]
    return re.split(r"^## ", rest, maxsplit=1, flags=re.MULTILINE)[0]


def _assert_identity_safe(text: str) -> None:
    assert "—" not in text
    # A 12-digit run inside a longer hex id is not an account number.
    assert not re.search(r"(?<![0-9a-f])\d{12}(?![0-9a-f])", text)
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found
    for prefix in HOME_PREFIXES:
        assert prefix not in text, prefix
    assert "@" not in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
    for forbidden in FORBIDDEN_STRINGS:
        assert forbidden not in text, forbidden
    for marker in LEAK_MARKERS:
        assert marker not in text, marker


def test_ops_log_has_the_heading_once_after_the_unshipped_section() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(PREVIOUS_HEADING + "\n") < text.index(HEADING + "\n")


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_ship_copy_and_restore(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 82 Offsite shipped\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
