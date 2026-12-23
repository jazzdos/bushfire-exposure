"""ADRs 0001 to 0009 and walkthrough 70 keep one shape, links and identity rules."""

import datetime
import re
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
# Built at runtime so this file stays clean under the identity scan.
HOME_PREFIX: Final = "/" + "home" + "/"
DECISIONS: Final = ROOT / "docs" / "decisions"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "70-adrs.md"
OPS_LOG: Final = ROOT / "docs" / "ops-log.md"
EM_DASH: Final = "\N{EM DASH}"

ADR_NUMBERS: Final = tuple(range(1, 10))
NEW_ADR_NUMBERS: Final = tuple(range(5, 10))
NEW_ADR_NAMES: Final = (
    "0005-pair-form-exposure-query-over-dissolved-buffer.md",
    "0006-same-id-hotspot-conflict-rule.md",
    "0007-postgis-data-on-ssd-path-from-host-config.md",
    "0008-dagster-webserver-binds-tailnet-only.md",
    "0009-off-site-copy-scope-and-no-read-credential.md",
)
EXPECTED_H2: Final = {"Context", "Decision", "Consequences"}
WALKTHROUGH_H2: Final = ["What changed", "Why", "How to check", "Likely questions"]

STEM: Final = re.compile(r"^000\d-[a-z0-9]+(-[a-z0-9]+)*$")
STATUS: Final = re.compile(
    r"^Status: (accepted|superseded[^,]*), (\d{4}-\d{2}-\d{2})\.$"
)
LINK: Final = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
SCHEME: Final = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")
TWELVE_DIGITS: Final = re.compile(r"\d{12}")
IPV4: Final = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
LOCAL_LINK_PREFIXES: Final = ("docs/walkthroughs/", "docs/research/")
OPS_LOG_RELATIVE: Final = "docs/ops-log.md"


def _adr_paths(number: int) -> list[Path]:
    """Return the ADR files for one number (exactly one is expected)."""
    return sorted(DECISIONS.glob(f"{number:04d}-*.md"))


def _adr_path(number: int) -> Path:
    """Return the single ADR file for a number, failing if it is missing."""
    paths = _adr_paths(number)
    assert len(paths) == 1, f"ADR {number:04d}: expected one file, found {paths}"
    return paths[0]


def _adr_text(number: int) -> str:
    """Read one ADR."""
    return _adr_path(number).read_text(encoding="utf-8")


def _h2_set(text: str) -> set[str]:
    """Collect the second-level headings of a markdown text."""
    return {line[3:].strip() for line in text.splitlines() if line.startswith("## ")}


def _h2_list(text: str) -> list[str]:
    """Collect the second-level headings of a markdown text in order."""
    return [line[3:].strip() for line in text.splitlines() if line.startswith("## ")]


def _github_slug(heading: str) -> str:
    """Return the GitHub anchor slug for a heading."""
    lowered = heading.strip().lower()
    kept = re.sub(r"[^\w\s-]", "", lowered)
    return kept.replace(" ", "-")


def _ops_log_slugs() -> set[str]:
    """Slugs of the second and third-level headings of docs/ops-log.md."""
    slugs: set[str] = set()
    for line in OPS_LOG.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^#{2,3} (.+)$", line)
        if match:
            slugs.add(_github_slug(match.group(1)))
    return slugs


def _link_targets(text: str) -> list[str]:
    """Markdown link targets in a text."""
    return LINK.findall(text)


def _relative_targets(text: str) -> list[str]:
    """Link targets that are relative file links (no scheme, not a bare anchor)."""
    return [
        target
        for target in _link_targets(text)
        if not SCHEME.match(target) and not target.startswith("#")
    ]


def test_adr_files_0001_to_0009_exist() -> None:
    for number in ADR_NUMBERS:
        path = _adr_path(number)
        assert STEM.match(path.stem), f"ADR {number:04d}: bad file name {path.name}"
    new_names = tuple(_adr_path(number).name for number in NEW_ADR_NUMBERS)
    assert new_names == NEW_ADR_NAMES


def test_adr_h2_set_matches_0001() -> None:
    reference = _h2_set(_adr_text(1))
    assert reference == EXPECTED_H2
    for number in ADR_NUMBERS:
        found = _h2_set(_adr_text(number))
        assert found == reference, f"ADR {number:04d}: headings {sorted(found)}"


def test_adr_title_and_status_line() -> None:
    today = datetime.date.today()
    for number in ADR_NUMBERS:
        lines = _adr_text(number).splitlines()
        title = re.match(rf"^# {number:04d} (\S.*)$", lines[0])
        assert title, f"ADR {number:04d}: bad title line {lines[0]!r}"
        statuses = [line for line in lines if STATUS.match(line)]
        assert len(statuses) == 1, f"ADR {number:04d}: status lines {statuses}"
        assert statuses[0] in lines[:5], f"ADR {number:04d}: status after line 5"
        match = STATUS.match(statuses[0])
        assert match
        date = datetime.date.fromisoformat(match.group(2))
        assert date <= today, f"ADR {number:04d}: status date {date} is in the future"


def test_new_adrs_link_existing_records() -> None:
    slugs = _ops_log_slugs()
    for number in NEW_ADR_NUMBERS:
        path = _adr_path(number)
        useful = 0
        for target in _relative_targets(path.read_text(encoding="utf-8")):
            file_part, _, fragment = target.partition("#")
            resolved = (path.parent / file_part).resolve()
            assert resolved.exists(), f"ADR {number:04d}: broken link {target}"
            relative = resolved.relative_to(ROOT).as_posix()
            if relative == OPS_LOG_RELATIVE:
                useful += 1
                assert fragment in slugs, (
                    f"ADR {number:04d}: ops-log anchor not found in {target}"
                )
            elif relative.startswith(LOCAL_LINK_PREFIXES):
                useful += 1
        assert useful >= 1, (
            f"ADR {number:04d}: no link to a walkthrough, research note or the ops log"
        )


def test_adr_0009_does_not_link_st_191c_records() -> None:
    targets = _link_targets(_adr_text(9))
    bad = [target for target in targets if "191c" in target]
    assert not bad, f"ADR 0009 links records that are not on main: {bad}"


def test_adrs_and_walkthrough_have_no_em_dash() -> None:
    paths = [_adr_path(number) for number in ADR_NUMBERS] + [WALKTHROUGH]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        assert EM_DASH not in text, f"{path.name} contains an em dash"


def test_new_files_are_identity_safe() -> None:
    paths = [_adr_path(number) for number in NEW_ADR_NUMBERS] + [WALKTHROUGH]
    for path in paths:
        text = path.read_text(encoding="utf-8")
        name = path.name
        assert TWELVE_DIGITS.search(text) is None, f"{name}: 12-digit number"
        addresses = [a for a in IPV4.findall(text) if a != "127.0.0.1"]
        assert not addresses, f"{name}: IPv4 addresses {addresses}"
        assert not EMAIL.findall(text), f"{name}: email-like string"
        assert "/Users/" not in text, f"{name}: absolute home path"
        assert HOME_PREFIX not in text, f"{name}: absolute home path"


def test_walkthrough_70_headings() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.splitlines()[0].startswith("# 70 ")
    assert _h2_list(text) == WALKTHROUGH_H2


def test_walkthrough_70_names_every_new_adr() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    missing = [name for name in NEW_ADR_NAMES if name not in text]
    assert not missing, f"walkthrough 70 does not name: {missing}"
