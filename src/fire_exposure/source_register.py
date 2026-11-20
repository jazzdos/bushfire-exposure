"""Read and upsert rows of the data source register (data/SOURCES.md).

The register is a markdown table. An upsert edits the raw text line by line, so
the header, the other rows and any prose around the table stay byte-identical.
A row whose URL cell carries a real FIRMS key or a secret query value is refused
before anything is written.
"""

# Adapted from accu-tracker/src/accu_tracker/sources.py at e4ab580

import os
import re
import tempfile
from dataclasses import astuple, dataclass, fields
from pathlib import Path
from typing import Final

from fire_exposure.http import MASK, redact

HEADER: Final = (
    "| dataset | URL (key removed) | licence | attribution | crs | retrieved "
    "| sha256 | redistribute_public |"
)
SEPARATOR: Final = "| --- | --- | --- | --- | --- | --- | --- | --- |"

_CELL_COUNT = 8
_KEY_PLACEHOLDER: Final = "<MAP_KEY>"
_LINE_ENDING = re.compile(r"(?:\r\n|\r|\n)\Z")


@dataclass(frozen=True)
class SourceRow:
    """One row of the register. Every field is the cell text."""

    dataset: str
    url: str
    licence: str
    attribution: str
    crs: str
    retrieved: str
    sha256: str
    redistribute_public: str

    def to_line(self) -> str:
        """Return the row as a markdown table line without a line ending."""
        return "| " + " | ".join(cell.strip() for cell in astuple(self)) + " |"

    @classmethod
    def from_line(cls, line: str) -> "SourceRow":
        """Parse a table line.

        Raises:
            ValueError: The line does not hold exactly 8 cells.
        """
        cells = _split_cells(line)
        if len(cells) != _CELL_COUNT:
            raise ValueError(
                f"expected {_CELL_COUNT} cells in a register row, got {len(cells)}"
            )
        return cls(*cells)


def _split_cells(line: str) -> list[str]:
    body = line.strip()
    body = body.removeprefix("|").removesuffix("|")
    return [cell.strip() for cell in body.split("|")]


def _content(line: str) -> str:
    """Return the line without its line ending."""
    return _LINE_ENDING.sub("", line)


def _table_span(lines: list[str]) -> tuple[int, int] | None:
    """Return (separator index, last table line index), or None without a table."""
    for index, line in enumerate(lines):
        if _content(line) != HEADER:
            continue
        sep = index + 1
        if sep >= len(lines) or _content(lines[sep]) != SEPARATOR:
            return None
        last = sep
        while last + 1 < len(lines) and lines[last + 1].startswith("|"):
            last += 1
        return sep, last
    return None


def read_rows(path: Path) -> list[SourceRow]:
    """Return the register rows in file order.

    An empty list means the file is missing or holds no table.
    """
    if not path.exists():
        return []
    lines = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    span = _table_span(lines)
    if span is None:
        return []
    sep, last = span
    return [SourceRow.from_line(_content(line)) for line in lines[sep + 1 : last + 1]]


def _check_url(url: str) -> None:
    cleaned = url.strip().strip("`").strip()
    cleaned = cleaned.replace(_KEY_PLACEHOLDER, MASK)
    if redact(cleaned) != cleaned:
        raise ValueError("url cell holds a key or secret query value")


def _validate(row: SourceRow) -> None:
    for field in fields(row):
        value: str = getattr(row, field.name)
        if any(char in value for char in "|\r\n"):
            raise ValueError(f"{field.name} must not contain a pipe or a newline")
    if not row.dataset.strip():
        raise ValueError("dataset must not be empty")
    _check_url(row.url)


def _write_atomic(path: Path, text: str) -> None:
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(text.encode("utf-8"))
        os.chmod(tmp_name, path.stat().st_mode & 0o777 if path.exists() else 0o644)
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def upsert(path: Path, row: SourceRow) -> bool:
    """Insert the row, or replace the row with the same dataset.

    Only the touched line changes. The file is rewritten only when the text
    differs, so repeating an upsert leaves it byte-identical.

    Args:
        path: The register file. It is created when missing.
        row: The row to store.

    Returns:
        True when the file changed.

    Raises:
        ValueError: A cell holds a pipe or a newline, the dataset is empty, the
            URL carries a key or secret value, or the file has no table header.
    """
    _validate(row)
    new_line = row.to_line()
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(path, f"# Data sources\n\n{HEADER}\n{SEPARATOR}\n{new_line}\n")
        return True

    current = path.read_bytes().decode("utf-8")
    lines = current.splitlines(keepends=True)
    span = _table_span(lines)
    if span is None:
        raise ValueError("register file has no table header")
    sep, last = span
    dataset = row.dataset.strip()

    for index in range(sep + 1, last + 1):
        if _split_cells(lines[index])[0] == dataset:
            ending = lines[index][len(_content(lines[index])) :]
            lines[index] = new_line + ending
            break
    else:
        tail = lines[last]
        if _content(tail) == tail:
            lines[last] = tail + "\n"
            lines.insert(last + 1, new_line)
        else:
            lines.insert(last + 1, new_line + "\n")

    updated = "".join(lines)
    if updated == current:
        return False
    _write_atomic(path, updated)
    return True
