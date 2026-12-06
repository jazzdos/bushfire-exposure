"""Walkthrough 33 keeps the required headings and stays identity-safe."""

import re
from pathlib import Path
from typing import Final

WALKTHROUGH: Final = (
    Path(__file__).resolve().parents[1] / "docs" / "walkthroughs" / "33-publish-s3.md"
)


def test_walkthrough_has_required_headings_in_order() -> None:
    text = WALKTHROUGH.read_text(encoding="utf-8")
    assert text.startswith("# 33 Publish to S3\n")
    assert "—" not in text
    assert not re.search(r"\d{12}", text)
    assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)
    assert "What cannot be checked before merge" in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    assert headings == [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
