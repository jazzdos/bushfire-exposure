"""Records of the runbook checks and the Last exercised updates (st-d91e)."""

import re
from pathlib import Path
from typing import Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
RUNBOOKS: Final = ROOT / "docs" / "runbooks"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "68-runbooks-exercised.md"
DATE: Final = "2026-12-17"
HEADING: Final = "## 2026-12-17 Runbook checks exercised"
PREVIOUS_HEADING: Final = (
    "## 2026-12-17 Off-site sync shipped, first copy confirmed and restored"
)
EXERCISED_LINK: Final = "../ops-log.md#2026-12-17-runbook-checks-exercised"
OFFSITE_LINK: Final = (
    "../ops-log.md#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored"
)
MAIN_SHA: Final = "a2ed9b2cb0e29fe079df0aa00b217adf5c4dc41b"
SECTION_NEEDLES: Final = (
    MAIN_SHA,
    "deploy/ship.sh --dry-run",
    "exit code 0",
    "9 planned lines",
    "systemctl --user list-timers",
    "fire-exposure-backup.timer",
    "fire-exposure-logrotate.timer",
    "fire-exposure-offsite.timer",
    "fire-exposure-restore-test.timer",
    "05:45:16Z",
    "05:46:01Z",
    "STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING",
    "0 runs",
    "restore-test.sh",
    "restore-test: PASS dump 2026-12-17.dump, basis sidecar, 10 tables",
    "0 DIFF",
    "0 rows in pg_database",
    "st-191c",
    "[Off-site sync shipped, first copy confirmed and restored]"
    "(#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored)",
    "no manual",
    "### Acceptance criteria",
)
WALKTHROUGH_NEEDLES: Final = (
    "docs/ops-log.md",
    "docs/runbooks/ship.md",
    "docs/runbooks/restore-local.md",
    "docs/runbooks/restore-offsite.md",
    "tests/test_runbooks_exercised_records.py",
    "67-runbooks.md",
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


def test_ops_log_has_the_heading_once_and_after_the_offsite_section() -> None:
    text = OPS_LOG.read_text(encoding="utf-8")
    assert text.count(HEADING + "\n") == 1
    assert text.index(PREVIOUS_HEADING + "\n") < text.index(HEADING + "\n")


@pytest.mark.parametrize("needle", SECTION_NEEDLES)
def test_ops_log_section_records_the_checks(needle: str) -> None:
    assert needle in _ops_log_section(HEADING)


def test_ops_log_section_is_identity_safe() -> None:
    _assert_identity_safe(_ops_log_section(HEADING))


@pytest.mark.parametrize("name", ("ship.md", "restore-local.md"))
def test_last_exercised_points_at_the_new_section(name: str) -> None:
    body = _last_exercised(name)
    assert DATE in body
    assert EXERCISED_LINK in body


def test_restore_offsite_last_exercised_keeps_the_offsite_link() -> None:
    assert OFFSITE_LINK in _last_exercised("restore-offsite.md")


def test_walkthrough_has_required_title_and_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 68 Runbooks exercised\n")
    headings = tuple(line for line in text.splitlines() if line.startswith("## "))
    assert headings == WALKTHROUGH_HEADINGS


@pytest.mark.parametrize("needle", WALKTHROUGH_NEEDLES)
def test_walkthrough_references_the_records(needle: str) -> None:
    assert needle in WALKTHROUGH.read_text(encoding="utf-8")


def test_walkthrough_is_identity_safe() -> None:
    _assert_identity_safe(WALKTHROUGH.read_text(encoding="utf-8"))
