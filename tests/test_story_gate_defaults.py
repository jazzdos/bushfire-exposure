"""Every story type in use has default gates in the story config.

The story CLI resolves a story's gates as
`story.gates ?? config.defaults[story.type] ?? []`, so a type with no
`defaults` entry closes with no gates. These tests fail when a story type
used in `stories/*.md` (other than epic, which is a container) has no entry.
The story files are only read.
"""

import json
import re
from pathlib import Path
from typing import Any, Final

import pytest

ROOT: Final = Path(__file__).resolve().parents[1]
CONFIG: Final = ROOT / ".agents" / "shousper-stories" / "config.json"
STORIES: Final = ROOT / "stories"
WALKTHROUGH: Final = ROOT / "docs" / "walkthroughs" / "80-story-gate-defaults.md"
EXEMPT_TYPES: Final = frozenset({"epic"})
EXPECTED_GATES: Final = ("test", "identity", "lint")

_TYPE_LINE: Final = re.compile(r"^type:\s*(\S+)\s*$", re.MULTILINE)


def load_config() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(CONFIG.read_text(encoding="utf-8"))
    return data


def _frontmatter(text: str) -> str:
    lines = text.splitlines()
    try:
        start = lines.index("---")
        end = lines.index("---", start + 1)
    except ValueError:
        return ""
    return "\n".join(lines[start + 1 : end])


def story_types() -> dict[str, list[str]]:
    """Map each story type used in stories/*.md to the sorted file names."""
    found: dict[str, list[str]] = {}
    for path in STORIES.glob("*.md"):
        match = _TYPE_LINE.search(_frontmatter(path.read_text(encoding="utf-8")))
        if match:
            found.setdefault(match.group(1), []).append(path.name)
    return {story_type: sorted(names) for story_type, names in found.items()}


def types_without_defaults(
    types: dict[str, list[str]], defaults: dict[str, list[str]]
) -> list[str]:
    return sorted(t for t in types if t not in EXEMPT_TYPES and t not in defaults)


def resolve_gates(
    story_gates: list[str] | None, story_type: str, config: dict[str, Any]
) -> list[str]:
    """Mirror upstream `story.gates ?? (config.defaults ?? {})[type] ?? []`."""
    if story_gates is not None:
        return story_gates
    defaults = config.get("defaults")
    if defaults is None:
        return []
    gates = defaults.get(story_type)
    return [] if gates is None else list(gates)


def test_every_non_epic_story_type_has_a_defaults_entry() -> None:
    types = story_types()
    missing = types_without_defaults(types, load_config()["defaults"])
    detail = ", ".join(f"{name} (for example {types[name][0]})" for name in missing)
    assert missing == [], f"story types with no defaults entry in config.json: {detail}"


def test_coverage_check_catches_a_missing_type() -> None:
    defaults = load_config()["defaults"]
    synthetic = {"widget": ["w.md"], "epic": ["e.md"], "feature": ["f.md"]}
    assert types_without_defaults(synthetic, defaults) == ["widget"]
    assert types_without_defaults({"epic": ["e.md"]}, defaults) == []


def test_story_types_are_found() -> None:
    types = set(story_types())
    assert types
    assert "feature" in types


@pytest.mark.parametrize("story_type", ["feature", "bug", "chore", "task", "spike"])
def test_type_defaults_to_test_identity_and_lint(story_type: str) -> None:
    config = load_config()
    assert config["defaults"][story_type] == list(EXPECTED_GATES)
    assert resolve_gates(None, story_type, config) == list(EXPECTED_GATES)


def test_explicit_gates_override_and_unknown_type_resolves_to_no_gates() -> None:
    config = load_config()
    assert resolve_gates(["test"], "task", config) == ["test"]
    assert resolve_gates([], "task", config) == []
    assert resolve_gates(None, "no-such-type", config) == []


@pytest.mark.parametrize(
    "gate",
    sorted({gate for gates in load_config()["defaults"].values() for gate in gates}),
)
def test_default_gate_is_a_defined_command_gate(gate: str) -> None:
    gates = load_config()["gates"]
    assert gate in gates
    assert gates[gate]["kind"] == "command"


def test_epic_has_no_defaults_entry() -> None:
    assert "epic" not in load_config()["defaults"]


def test_walkthrough_has_required_headings_in_order() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 80 Story gate defaults\n")
    assert "\N{EM DASH}" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
