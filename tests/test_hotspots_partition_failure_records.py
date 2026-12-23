"""Records of the daily hotspots failure for partition 2026-12-04 (st-5b19).

Pins the ops-log section, walkthrough 62, the pointer added to walkthrough 10,
and the earlier 2026-12-07 removal section, which stays as history.
"""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
# Built at runtime so this file stays clean under the identity scan.
HOME_PREFIX: Final = "/" + "home" + "/"
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGHS: Final = ROOT / "docs" / "walkthroughs"
WALKTHROUGH: Final = WALKTHROUGHS / "62-hotspots-partition-failure.md"
WALKTHROUGH_10: Final = WALKTHROUGHS / "10-slice-replace.md"
HEADING: Final = "## 2026-12-07 Daily hotspots failure for partition 2026-12-04"
REMOVAL_HEADING: Final = (
    "## 2026-12-07 Old PostGIS data directory removed from the USB disk"
)
SECTION_NEEDLES: Final = (
    "38f45ecf-6202-4bcd-9c0d-2538697c93c9",
    "e97a3489-b924-442d-8160-b8938f1fe4de",
    "67843bd7-740d-4b44-a5a6-a47c670fde7a",
    "02f31f308eabc918696743d05696ddf618c78ab2",
    "18edda615d590dd684363122d7109551bd3aa967",
    "STEP_FAILURE",
    "DuplicateHotspotError",
    "VIIRS_NOAA20_NRT",
    "conflicts_resolved",
    "deploy/ship.sh",
    "single-partition",
    "Jarrod",
    "### Acceptance criteria",
)
WALKTHROUGH_HEADINGS: Final = (
    "## What changed",
    "## Why",
    "## How to check",
    "## Likely questions",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "10-slice-replace.md",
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
    assert "\u2014" not in text
    assert not re.search(r"\d{12}", text)
    found = set(re.findall(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text))
    assert found <= {"127.0.0.1"}, found
    assert "/Users/" not in text
    assert HOME_PREFIX not in text
    assert "@" not in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
    for forbidden in FORBIDDEN_STRINGS:
        assert forbidden not in text, forbidden


def test_ops_log_has_the_failure_heading_once_after_the_removal() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(REMOVAL_HEADING + "\n") < text.index(HEADING + "\n")


def test_removal_section_heading_is_still_present_once() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(REMOVAL_HEADING + "\n") == 1


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_failure_section_records_the_readings(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_failure_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 62 Daily hotspots failure for partition 2026-12-04\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))


def test_walkthrough_ssh_lines_quote_the_remote_command() -> None:
    for line in WALKTHROUGH.read_text(encoding="utf-8").splitlines():
        if line.startswith("ssh luminosity "):
            assert line[len("ssh luminosity ") :][:1] in ("'", '"'), line


def test_walkthrough_has_an_ssh_line() -> None:
    lines = WALKTHROUGH.read_text(encoding="utf-8").splitlines()
    assert any(line.startswith("ssh luminosity ") for line in lines)


def test_walkthrough_10_points_to_walkthrough_62() -> None:
    text = WALKTHROUGH_10.read_text(encoding="utf-8")
    assert "62-hotspots-partition-failure.md" in text
