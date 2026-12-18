"""Records of the first daily run after the 2026-12-17 ship (st-4819)."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "85-first-run-after-ship.md"
HEADING: Final = "## 2026-12-18 First daily run after the 2026-12-17 ship"
PREVIOUS_HEADING: Final = "## 2026-12-17 Main shipped with migrations 7201 and 7301"
SHIP_SHA: Final = "e128a01f261564246f744187a01ea89b57fe6da0"
DAILY_RUN_IDS: Final = (
    "eb0c22e3-974b-43fd-a234-13814921d0ba",
    "a60f3986-2a80-47ef-9984-0b6cbc6644d2",
    "693fdf59-8db3-4ab7-9696-1813a901fee4",
    "f555381c-894e-4986-86dd-bf130664df0b",
    "29467ea2-01e8-4f36-8831-fc35bda3ffdf",
)
SITE_RUN_ID: Final = "1368c180-251e-40d0-90de-40c9ab1816d0"
SECTION_NEEDLES: Final = (
    SHIP_SHA,
    *DAILY_RUN_IDS,
    SITE_RUN_ID,
    "04:33:53Z",
    "04:30Z to 15:00Z",
    "02:17:07Z",
    "02:22:41Z",
    "SUCCESS",
    "site_after_daily",
    "daily_refresh",
    "fetch_log_no_change",
    "fetch_log_no_truncate",
    "verify_no_change",
    "verify_no_truncate",
    "append only",
    "data/postal_areas.geojson",
    "poa_code_2021",
    "HTTP 200",
    "385 features",
    "385 rows",
    "15 rows",
    "### Clock and preflight",
    "### Daily run",
    "### Site publish run",
    "### Fetch log and triggers",
    "### Public site",
    "### Deviations and observations",
    "### Acceptance criteria",
    "no manual",
    "the public CloudFront domain recorded in the README",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "tests/test_first_run_after_ship_records.py",
    "## 2026-12-18 First daily run after the 2026-12-17 ship",
    "poa_code_2021",
    "04:30Z",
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
    ".cloudfront.net",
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
    assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)
    for prefix in HOME_PREFIXES:
        assert prefix not in text, prefix
    assert "@" not in text
    assert not re.search(r"AKIA[0-9A-Z]{16}", text)
    for forbidden in FORBIDDEN_STRINGS:
        assert forbidden not in text, forbidden
    for marker in LEAK_MARKERS:
        assert marker not in text, marker


def test_ops_log_has_the_heading_once_after_the_ship_entry() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(PREVIOUS_HEADING + "\n") < text.index(HEADING + "\n")


def test_ops_log_heading_directly_follows_the_ship_entry() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    after_ship = text.split(PREVIOUS_HEADING + "\n", 1)[1]
    headings = re.findall(r"^## .*$", after_ship, flags=re.MULTILINE)
    assert headings[0] == HEADING


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_first_run(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_ops_log_section_gives_a_verdict_for_each_criterion() -> None:
    section = _ops_log_section(HEADING)
    criteria = section.split("### Acceptance criteria\n", 1)[1]
    lines = [line for line in criteria.splitlines() if re.match(r"^[1-4]\. ", line)]
    assert len(lines) == 4
    for line in lines:
        assert re.search(r"\b(Met|Not met)\b", line), line


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 85 First run after the 2026-12-17 ship\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
