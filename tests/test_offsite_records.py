"""The off-site records: ops-log section, standards patch and walkthrough 37."""

import re
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
PATCH: Final = ROOT / "docs" / "handoffs" / "2026-12-standards-inventory-offsite.patch"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "37-offsite.md"
HEADING: Final = "## 2026-12-08 Off-site sync added, not yet shipped"
NOREPLY: Final = "33918812+jazzdos@users.noreply.github.com"
TRAILER: Final = "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"


def _ops_log_section(heading: str) -> str:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert heading + "\n" in text, heading
    rest = text.split(heading + "\n", 1)[1]
    return re.split(r"^## ", rest, maxsplit=1, flags=re.MULTILINE)[0]


def _assert_identity_safe(text: str) -> None:
    assert "—" not in text
    assert not re.search(r"\d{12}", text)
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found


def test_ops_log_section_records_the_off_site_sync() -> None:
    section = _ops_log_section(HEADING)
    for needle in (
        "jazzdos-fire-exposure-backup",
        "fire-exposure offsite-sync",
        "BACKUP_AWS_ACCESS_KEY_ID",
        "follow-up",
        "GetObject",
    ):
        assert needle in section, needle


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_patch_touches_the_inventory_and_changelog() -> None:
    text = PATCH.read_text(encoding="utf-8")
    assert "diff --git a/inventory/projects.md b/inventory/projects.md" in text
    assert "diff --git a/CHANGELOG.md b/CHANGELOG.md" in text
    assert "inventory/luminosity.md" not in text
    assert TRAILER in text
    assert NOREPLY in text
    assert "jazzdos-fire-exposure-backup" in text


def test_patch_is_identity_safe() -> None:
    text = PATCH.read_text(encoding="utf-8")
    assert not re.search(r"\d{12}", text)
    emails = set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text))
    assert emails <= {NOREPLY, "noreply@anthropic.com"}, emails
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found


def test_walkthrough_has_required_headings_in_order() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 37 Off-site copy\n")
    _assert_identity_safe(text)
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
