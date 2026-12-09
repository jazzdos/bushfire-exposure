"""README.md keeps its links, sections, screenshot and identity rules intact."""

import re
import subprocess
from pathlib import Path, PurePosixPath
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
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
    broken = sorted({path for path in paths if path not in tracked})
    assert not broken, f"links that are not tracked files: {broken}"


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
    assert "—" not in text
    assert re.search(r"\d{12}", text) is None
    assert "/Users/" not in text
    assert "/home/" not in text
    addresses = [a for a in IPV4.findall(text) if a != "127.0.0.1"]
    assert not addresses, f"IPv4 addresses: {addresses}"
    assert not EMAIL.findall(text), "an email-like string is present"
    values = MAP_KEY_VALUE.findall(text)
    assert all(value.startswith("<") for value in values), (
        f"MAP_KEY assigned a non-placeholder: {values}"
    )


def test_links_to_all_four_adrs() -> None:
    # The README gains the later ADRs in story D6, which widens this test.
    adrs = sorted(
        path.name for path in (ROOT / "docs" / "decisions").glob("000[1-4]-*.md")
    )
    assert len(adrs) == 4
    text = _readme_text()
    missing = [name for name in adrs if name not in text]
    assert not missing, f"ADRs not mentioned: {missing}"


def test_run_it_locally_commands_present() -> None:
    text = _readme_text()
    assert "scripts/db-up" in text
    assert "fire-exposure demo" in text
    section = " ".join(_section(text, "Run it locally").lower().split())
    assert "no network access" in section
    assert "no firms key" in section
