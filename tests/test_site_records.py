"""The H4 records: the ops-log section and the standards inventory patch."""

import re
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
PATCH: Final = ROOT / "docs" / "handoffs" / "2026-12-standards-inventory-site.patch"
HEADING: Final = "## 2026-12-06 H4: S3 and CloudFront applied"
NOREPLY: Final = "33918812+jazzdos@users.noreply.github.com"
TRAILER: Final = "Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>"


def _ops_log_section(heading: str) -> str:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert heading + "\n" in text, heading
    rest = text.split(heading + "\n", 1)[1]
    return re.split(r"^## ", rest, maxsplit=1, flags=re.MULTILINE)[0]


def test_ops_log_section_records_the_applied_resources() -> None:
    section = _ops_log_section(HEADING)
    for needle in (
        "jazzdos-fire-exposure-site",
        "jazzdos-fire-exposure-backup",
        "dezbazxl8aqhc.cloudfront.net",
        "EOI8ASOXCUZUN",
        "ap-southeast-2",
        "SITE_AWS_ACCESS_KEY_ID",
        "fire-exposure",
        "luminosity",
    ):
        assert needle in section, needle


def test_ops_log_section_records_the_create_counts_and_local_state() -> None:
    section = _ops_log_section(HEADING)
    assert re.search(r"\b4\b[^.\n]*create|create[^.\n]*\b4\b", section)
    assert re.search(r"\b16\b[^.\n]*create|create[^.\n]*\b16\b", section)
    assert "local and untracked" in section


def test_ops_log_section_is_identity_safe() -> None:
    section = _ops_log_section(HEADING)
    assert "—" not in section
    assert not re.search(r"\d{12}", section)
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", section))
    assert found <= {"127.0.0.1"}, found


def test_patch_touches_the_inventory_and_changelog() -> None:
    text = PATCH.read_text(encoding="utf-8")
    assert "diff --git a/inventory/projects.md b/inventory/projects.md" in text
    assert "diff --git a/CHANGELOG.md b/CHANGELOG.md" in text
    assert "inventory/luminosity.md" not in text
    assert TRAILER in text
    assert "jazzdos-fire-exposure-site" in text


def test_patch_is_identity_safe() -> None:
    text = PATCH.read_text(encoding="utf-8")
    assert not re.search(r"\d{12}", text)
    emails = set(re.findall(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text))
    allowed = {NOREPLY, "noreply@anthropic.com"}
    assert emails <= allowed, emails
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found
