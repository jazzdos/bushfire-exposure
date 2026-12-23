"""README.md keeps its links, sections, screenshot and identity rules intact."""

import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
# Built at runtime so this file stays clean under the identity scan.
HOME_PREFIX: Final = "/" + "home" + "/"
README: Final = ROOT / "README.md"
SCREENSHOT: Final = "docs/images/live-site.png"
SCREENSHOT_MAX_BYTES: Final = 500_000
MIN_RELATIVE_LINKS: Final = 5
REQUIRED_H2: Final = (
    "What and why",
    "Data sources and licences",
    "Architecture",
    "Exposure method and limits",
    "Run it locally",
    "Query plan",
    "Map",
    "Operations",
    "Decisions",
)
INLINE_TARGET: Final = re.compile(
    r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)"
)
REFERENCE_TARGET: Final = re.compile(r"^\s{0,3}\[[^\]]+\]:\s*<?(\S+?)>?(?:\s+.*)?$")
IPV4: Final = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
EMAIL: Final = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
MAP_KEY_VALUE: Final = re.compile(r"MAP_KEY=(\S*)")
EXTERNAL_PREFIXES: Final = ("http://", "https://", "mailto:")
DESIGN_DOC: Final = ROOT / "docs" / "plans" / "2026-11-20-bushfire-exposure-design.md"
AGENTS: Final = ROOT / "AGENTS.md"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "71-readme-refresh.md"
STALE_SPEC_PHRASE: Final = "The design doc is the spec"
STALE_PURPOSE_PHRASE: Final = "The spec is"
WALKTHROUGH_78: Final = ROOT / "docs" / "walkthroughs" / "78-agents-purpose.md"
WALKTHROUGH_H2: Final = ("What changed", "Why", "How to check", "Likely questions")
ADR_COUNT: Final = 9
BANNER_WINDOW: Final = 4
DESIGN_HEAD_LINES: Final = 6


def _readme_text() -> str:
    return README.read_text(encoding="utf-8")


def _tracked_files() -> set[str]:
    result = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, check=True, text=True, capture_output=True
    )
    return {line for line in result.stdout.splitlines() if line}


def _outside_fences(text: str) -> list[str]:
    """Return the lines of `text` that are not inside a fenced code block."""
    kept: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
            continue
        if not in_fence:
            kept.append(line)
    return kept


def _h2_headings(text: str) -> list[str]:
    lines = _outside_fences(text)
    return [line[3:].strip() for line in lines if line.startswith("## ")]


def _link_targets(text: str) -> list[str]:
    targets: list[str] = []
    for line in _outside_fences(text):
        targets.extend(INLINE_TARGET.findall(line))
        reference = REFERENCE_TARGET.match(line)
        if reference:
            targets.append(reference.group(1))
    return targets


def _relative_paths(text: str) -> list[str]:
    """Repo-relative POSIX paths for every non-external, non-anchor link."""
    paths: list[str] = []
    for target in _link_targets(text):
        if target.startswith(EXTERNAL_PREFIXES) or target.startswith("#"):
            continue
        bare = target.split("#", 1)[0].split("?", 1)[0]
        if not bare:
            continue
        resolved = PurePosixPath(README.parent.relative_to(ROOT).as_posix()) / bare
        parts: list[str] = []
        for part in resolved.parts:
            if part == "..":
                if parts:
                    parts.pop()
            elif part != ".":
                parts.append(part)
        paths.append("/".join(parts))
    return paths


def _section(text: str, heading: str) -> str:
    """The text of one H2 section, up to the next H2."""
    lines = text.splitlines()
    in_fence = False
    collected: list[str] = []
    inside = False
    for line in lines:
        if line.lstrip().startswith("```"):
            in_fence = not in_fence
        if not in_fence and line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip() == heading
            continue
        if inside:
            collected.append(line)
    return "\n".join(collected)


def test_every_relative_link_resolves_to_a_tracked_file() -> None:
    paths = _relative_paths(_readme_text())
    assert len(paths) >= MIN_RELATIVE_LINKS, f"only {len(paths)} relative links found"
    tracked = _tracked_files()
    directories = {
        parent.as_posix()
        for name in tracked
        for parent in PurePosixPath(name).parents
        if parent.as_posix() != "."
    }
    broken = sorted(
        {path for path in paths if path not in tracked and path not in directories}
    )
    assert not broken, f"links that are neither tracked files nor directories: {broken}"


def test_required_h2_sections_in_order() -> None:
    remaining = iter(_h2_headings(_readme_text()))
    missing = [name for name in REQUIRED_H2 if name not in remaining]
    assert not missing, f"H2 sections missing or out of order from: {missing}"


def test_has_fenced_mermaid_block() -> None:
    lines = _readme_text().splitlines()
    assert "```mermaid" in lines, "no ```mermaid fence"
    opening = lines.index("```mermaid")
    assert any(line.strip() == "```" for line in lines[opening + 1 :]), (
        "mermaid block is not closed"
    )


def test_mentions_geolocation_error() -> None:
    assert "geolocation error" in _readme_text()


def test_screenshot_is_tracked_and_under_500_kb() -> None:
    text = _readme_text()
    assert re.search(rf"!\[[^\]]*\]\({re.escape(SCREENSHOT)}\)", text), (
        f"README does not embed {SCREENSHOT}"
    )
    assert SCREENSHOT in _tracked_files()
    assert (ROOT / SCREENSHOT).stat().st_size < SCREENSHOT_MAX_BYTES


def test_readme_is_identity_safe() -> None:
    text = _readme_text()
    assert "\u2014" not in text
    assert re.search(r"\d{12}", text) is None
    assert "/Users/" not in text
    assert HOME_PREFIX not in text
    addresses = [a for a in IPV4.findall(text) if a != "127.0.0.1"]
    assert not addresses, f"IPv4 addresses: {addresses}"
    assert not EMAIL.findall(text), "an email-like string is present"
    values = MAP_KEY_VALUE.findall(text)
    assert all(value.startswith("<") for value in values), (
        f"MAP_KEY assigned a non-placeholder: {values}"
    )


def test_links_to_every_adr() -> None:
    adrs = sorted(
        path.name
        for path in (ROOT / "docs" / "decisions").glob("[0-9][0-9][0-9][0-9]-*.md")
    )
    prefixes = [name[:4] for name in adrs]
    assert prefixes == [f"{n:04d}" for n in range(1, ADR_COUNT + 1)]
    text = _readme_text()
    missing = [name for name in adrs if name not in text]
    assert not missing, f"ADRs not mentioned: {missing}"


def test_operations_section_links_architecture_runbooks_and_ops_log() -> None:
    text = _readme_text()
    targets = INLINE_TARGET.findall(_section(text, "Operations"))
    for expected in ("docs/architecture.md", "docs/runbooks/", "docs/ops-log.md"):
        assert expected in targets, f"Operations does not link {expected}"
    headings = _h2_headings(text)
    assert headings[headings.index("Decisions") - 1] == "Operations"


def test_method_section_links_the_method_document() -> None:
    targets = INLINE_TARGET.findall(
        _section(_readme_text(), "Exposure method and limits")
    )
    assert "docs/method.md" in targets


def test_readme_has_no_stale_claims_and_links_the_sort_spill_walkthrough() -> None:
    text = _readme_text()
    assert "follow-up st-970e" not in text
    assert "Terra MODIS observations cease" not in text
    assert "docs/walkthroughs/54-abs-exposed-sort-spill.md" in _relative_paths(text)


def test_design_doc_carries_the_original_plan_banner() -> None:
    lines = DESIGN_DOC.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# Bushfire exposure monitor: design"
    nonblank = [i for i, line in enumerate(lines) if i > 0 and line.strip()]
    banner = nonblank[0]
    assert banner < BANNER_WINDOW, f"banner is on line {banner + 1}"
    assert lines[banner].startswith(">")
    assert "original plan of 2026-11-20" in lines[banner]
    targets = INLINE_TARGET.findall(lines[banner])
    assert "../architecture.md" in targets
    resolved = (DESIGN_DOC.parent / "../architecture.md").resolve().relative_to(ROOT)
    assert resolved.as_posix() == "docs/architecture.md"
    assert "docs/architecture.md" in _tracked_files()
    assert lines[nonblank[1]].startswith(
        "Status: approved section by section on 2026-11-20"
    )
    assert not any("\u2014" in line for line in lines[:DESIGN_HEAD_LINES])


def test_agents_lists_every_adr_and_points_at_architecture() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    bullets = [
        line
        for line in _section(text, "Locked decisions").splitlines()
        if line.startswith("- ")
    ]
    for number in range(1, ADR_COUNT + 1):
        prefix = f"- ADR {number:04d}"
        assert any(line.startswith(prefix) for line in bullets), prefix
    assert "docs/architecture.md" in _section(text, "Purpose")


def test_agents_board_conventions_name_the_original_plan_and_architecture() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    assert STALE_SPEC_PHRASE not in text, "AGENTS.md still calls the design the spec"
    section = _section(text, "Board conventions")
    assert section.strip(), "AGENTS.md has no Board conventions section"
    assert "docs/architecture.md" in section, "Board conventions omit architecture.md"
    assert "original plan" in section, "Board conventions omit 'original plan'"
    assert "docs/plans/2026-11-20-bushfire-exposure-design.md" in section, (
        "Board conventions omit the design doc path"
    )
    assert "docs/plans/2026-11-20-story-refs.md" in section, (
        "Board conventions omit the story refs map"
    )


def test_agents_purpose_names_the_original_plan_and_architecture() -> None:
    text = AGENTS.read_text(encoding="utf-8")
    section = _section(text, "Purpose")
    assert section.strip(), "AGENTS.md has no Purpose section"
    assert STALE_PURPOSE_PHRASE not in section, (
        "Purpose still calls the design the spec"
    )
    assert "original plan" in section, "Purpose omits 'original plan'"
    assert "docs/plans/2026-11-20-bushfire-exposure-design.md" in section, (
        "Purpose omits the design doc path"
    )
    assert "docs/architecture.md" in section, "Purpose omits architecture.md"


def test_walkthrough_71_is_complete_and_identity_safe() -> None:
    assert WALKTHROUGH.is_file(), "docs/walkthroughs/71-readme-refresh.md is missing"
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert tuple(_h2_headings(text)) == WALKTHROUGH_H2
    assert "\u2014" not in text
    assert "/Users/" not in text
    assert re.search(r"\d{12}", text) is None
    addresses = [a for a in IPV4.findall(text) if a != "127.0.0.1"]
    assert not addresses, f"IPv4 addresses: {addresses}"
    assert not EMAIL.findall(text), "an email-like string is present"


def test_walkthrough_78_is_complete_and_identity_safe() -> None:
    assert WALKTHROUGH_78.is_file(), "docs/walkthroughs/78-agents-purpose.md is missing"
    text = WALKTHROUGH_78.read_text(encoding="utf-8")
    assert tuple(_h2_headings(text)) == WALKTHROUGH_H2
    assert "\u2014" not in text
    assert "/Users/" not in text
    assert re.search(r"\d{12}", text) is None
    addresses = [a for a in IPV4.findall(text) if a != "127.0.0.1"]
    assert not addresses, f"IPv4 addresses: {addresses}"
    assert not EMAIL.findall(text), "an email-like string is present"


def test_run_it_locally_commands_present() -> None:
    text = _readme_text()
    assert "scripts/db-up" in text
    assert "fire-exposure demo" in text
    section = " ".join(_section(text, "Run it locally").lower().split())
    assert "no network access" in section
    assert "no firms key" in section
