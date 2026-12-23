"""Records of the old PostGIS data directory removal (st-470e).

Pins the ops-log section and walkthrough 61, the pointer added to walkthrough
55, and the rollback text of the 2026-12-05 move section, which stays as
history.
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
WALKTHROUGH: Final = WALKTHROUGHS / "61-old-pg-dir-removed.md"
WALKTHROUGH_55: Final = WALKTHROUGHS / "55-postgis-data-on-ssd.md"
HEADING: Final = "## 2026-12-07 Old PostGIS data directory removed from the USB disk"
MOVE_HEADING: Final = "## 2026-12-05 PostGIS data directory moved to the root SSD"
SECTION_NEEDLES: Final = (
    "st-2bfd",
    "/mnt/data/fire-exposure/pg",
    "/srv/fire-exposure/pg",
    "--network none",
    "--pull never",
    "-mindepth 1 -delete",
    "rmdir",
    "daily_refresh",
    "pg_restore --list",
    "pg_dump",
    "2549",
    "787,409,578",
    "LOADED",
    "no longer applies",
    "### Acceptance criteria",
)
MOVE_SECTION_KEPT: Final = (
    "1. Set `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg` in "
    "`~/.config/fire-exposure/host.env`.",
    "Removal is not part of this story.",
)
WALKTHROUGH_HEADINGS: Final = (
    "## What changed",
    "## Why",
    "## How to check",
    "## Likely questions",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "/mnt/data/fire-exposure/pg",
    "pg_dump",
    "55-postgis-data-on-ssd.md",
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


def test_ops_log_has_the_removal_heading_once_after_the_move() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(MOVE_HEADING + "\n") < text.index(HEADING + "\n")


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_removal_section_records_the_readings(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_removal_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


@pytest.mark.parametrize("kept", MOVE_SECTION_KEPT)
def test_move_section_keeps_its_rollback_text(kept: str) -> None:
    assert kept in _ops_log_section(MOVE_HEADING)


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 61 Old PostGIS data directory removed\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_removal(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))


def test_walkthrough_ssh_lines_quote_the_remote_command() -> None:
    for line in WALKTHROUGH.read_text(encoding="utf-8").splitlines():
        if line.startswith("ssh luminosity "):
            assert line[len("ssh luminosity ")] in "'\"", line


def test_walkthrough_55_points_to_walkthrough_61() -> None:
    text = WALKTHROUGH_55.read_text(encoding="utf-8")
    assert "61-old-pg-dir-removed.md" in text
