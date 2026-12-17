"""Records of the ship of main with migrations 7201 and 7301 (st-2b0c)."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
RUNBOOKS: Final = ROOT / "docs" / "runbooks"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "84-main-shipped-2026-12-17.md"
HEADING: Final = "## 2026-12-17 Main shipped with migrations 7201 and 7301"
PREVIOUS_HEADING: Final = "## 2026-12-17 Runbook checks exercised"
SHIPPED_LINK: Final = (
    "../ops-log.md#2026-12-17-main-shipped-with-migrations-7201-and-7301"
)
SHIP_SHA: Final = "e128a01f261564246f744187a01ea89b57fe6da0"
PREVIOUS_RELEASE: Final = "28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece"
SECTION_NEEDLES: Final = (
    SHIP_SHA,
    PREVIOUS_RELEASE,
    "deploy/ship.sh",
    "--dry-run",
    "7201_meta_append_only",
    "7301_first_reported_latest_views",
    "meta.schema_migrations",
    "FIRE_EXPOSURE_GIT_SHA",
    "### Preflight",
    "### Compatibility of the previous release",
    "### Ship",
    "### Health after the ship",
    "### Deviations and observations",
    "### Acceptance criteria",
    "no manual",
    "deploy/backup/install.sh",
    "12 rows",
    "14 rows",
    "08:21:36Z",
    "08:22:05Z",
    "08:22:20Z",
    "08:23:10Z",
    "9 planned lines",
    "exit code 0",
    "NRestarts 0",
    "SUCCESS 526, FAILURE 9 and CANCELED 350",
    "fetch_log_no_change",
    "verify_no_change",
    "mart.exposure_first_reported",
    "mart.exposure_latest",
    "mart.exposure_history_version",
    "no rollback",
    "restore-test.sh",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "deploy/ship.sh",
    "tests/test_main_shipped_records.py",
    SHIP_SHA,
    PREVIOUS_RELEASE,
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


def _last_exercised(name: str) -> str:
    text = (RUNBOOKS / name).read_text(encoding="utf-8")
    parts = text.split("\n## Last exercised\n")
    assert len(parts) == 2, name
    assert not re.search(r"^## ", parts[1], flags=re.MULTILINE), name
    return parts[1]


def _assert_identity_safe(text: str) -> None:
    assert "\u2014" not in text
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


def test_ops_log_has_the_heading_once_after_the_runbook_checks() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(PREVIOUS_HEADING + "\n") < text.index(HEADING + "\n")


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_ship(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_ship_runbook_last_exercised_points_at_the_ship_section() -> None:
    body = _last_exercised("ship.md")
    assert SHIPPED_LINK in body
    assert "2026-12-17" in body


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 84 Main shipped 2026-12-17\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
