"""Records of the shipped hotspots conflict fix (st-34c7): ops-log, walkthrough 63."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
# Built at runtime so this file stays clean under the identity scan.
HOME_PREFIX: Final = "/" + "home" + "/"
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "63-hotspots-fix-shipped.md"
HEADING: Final = "## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded"
FAILURE_HEADING: Final = "## 2026-12-07 Daily hotspots failure for partition 2026-12-04"
SHIPPED_SHA: Final = "b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3"
RUN_1204: Final = "200b4139-d9b2-4595-bbdf-e524489acbda"
SECTION_NEEDLES: Final = (
    SHIPPED_SHA,
    "deploy/ship.sh",
    "--dry-run",
    "conflicts_resolved",
    "conflicts_resolved 2",
    "core.hotspot_slice",
    "mart.exposure_daily",
    "VIIRS_NOAA20",
    "VIIRS_NOAA21",
    "MODIS",
    "emergency-wa-notice",
    "www.emergency.wa.gov.au",
    "dezbazxl8aqhc.cloudfront.net",
    "site_after_daily",
    "LOADED",
    "RUNNING",
    "site:2026-12-08",
    RUN_1204,
    "### Acceptance criteria",
    "no manual",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "62-hotspots-partition-failure.md",
    "conflicts_resolved",
    "deploy/ship.sh",
    "site:2026-12-08",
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


def test_ops_log_has_the_heading_once_after_the_failure_section() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(FAILURE_HEADING + "\n") < text.index(HEADING + "\n")


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_ship_and_the_load(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 63 Hotspots fix shipped\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
