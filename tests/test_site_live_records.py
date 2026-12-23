"""The live-site records: the ops-log section and walkthrough 59."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
# Built at runtime so this file stays clean under the identity scan.
HOME_PREFIX: Final = "/" + "home" + "/"
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "59-site-live.md"
HEADING: Final = "## 2026-12-06 Site publisher shipped and live site confirmed"
SHIPPED_SHA: Final = "6d070698ae23648d11606a09768134a4bd296800"
SECTION_NEEDLES: Final = (
    SHIPPED_SHA,
    "deploy/ship.sh",
    "site_job",
    "site_after_daily",
    "site:2026-12-07",
    "dezbazxl8aqhc.cloudfront.net",
    "index.html",
    "status.json",
    "200",
    "403",
    "exactly one",
    "RUNNING",
)
WALKTHROUGH_NEEDLES: Final = ("site:2026-12-07", "docs/ops-log.md", "site_after_daily")
WALKTHROUGH_HEADINGS: Final = (
    "## What changed",
    "## Why",
    "## How to check",
    "## Likely questions",
)
FORBIDDEN_STRINGS: Final = ("SECRET_ACCESS_KEY=", "MAP_KEY=", "POSTGRES_PASSWORD=")


def _ops_log_section(heading: str) -> str:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(heading + "\n") == 1, heading
    rest = text.split(heading + "\n", 1)[1]
    return re.split(r"^## ", rest, maxsplit=1, flags=re.MULTILINE)[0]


def _assert_identity_safe(text: str) -> None:
    assert "—" not in text
    assert not re.search(r"\d{12}", text)
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found
    assert "/Users/" not in text
    assert HOME_PREFIX not in text
    assert "@" not in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
    for forbidden in FORBIDDEN_STRINGS:
        assert forbidden not in text, forbidden


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_live_confirmation(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 59 Site live\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_live_run(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
