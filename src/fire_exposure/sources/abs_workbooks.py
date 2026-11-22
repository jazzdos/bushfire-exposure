"""Parsers for ABS 2021 Mesh Block workbooks.

Two workbooks are read: the Mesh Block counts (one ``Table N`` sheet per
state or territory, with dwelling and person counts) and the Mesh Block to
Postal Area (POA) allocation.

Person is the count of usual residents. ABS randomly adjusts the cells of
the counts tables to protect confidentiality, so small values are not exact.
The allocation workbook has no state field, so the caller supplies the
``state_code`` used to filter the counts (S13b reads it from areas.toml).
"""

# Adapted from env-health/dataplatform/adapters/abs_meshblock.py at 1756ff1

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from openpyxl import load_workbook
from openpyxl.worksheet._read_only import ReadOnlyWorksheet

MB_CODE_COLUMN: Final = "MB_CODE_2021"
POA_CODE_COLUMN: Final = "POA_CODE_2021"
COUNTS_COLUMNS: Final = (
    MB_CODE_COLUMN,
    "MB_CATEGORY_NAME_2021",
    "AREA_ALBERS_SQKM",
    "Dwelling",
    "Person",
    "State",
)

# Exact (upper case) MB_CATEGORY_NAME_2021 values read from the real 2021
# 'Mesh Block Counts, 2021.xlsx'. ABS leaves AREA_ALBERS_SQKM blank on these
# non-spatial mesh blocks, and Dwelling blank on NOUSUALRESIDENCE only.
NON_SPATIAL_CATEGORIES: Final = frozenset(
    {"SHIPPING", "MIGRATORY", "OFFSHORE", "NOUSUALRESIDENCE"}
)
NO_DWELLING_CATEGORY: Final = "NOUSUALRESIDENCE"

_TABLE_SHEET_PATTERN: Final = re.compile(r"^Table \d+(\.\d+)?$", re.IGNORECASE)
_MB_CODE_PATTERN: Final = re.compile(r"^[0-9A-Za-z]{11}$")
_POSTAL_AREA_WIDTH: Final = 4


class AbsLayoutError(ValueError):
    """An ABS workbook does not have the layout the parser expects."""


@dataclass(frozen=True, slots=True)
class MbCount:
    """Counts for one Mesh Block.

    Args:
        mb_code_2021: Eleven character Mesh Block code, kept as text.
        mb_category: Mesh Block category name, such as ``Residential``.
        area_albers_sqkm: Area in square kilometres (Albers equal area), or
            None where ABS leaves the area blank for a non-spatial category
            (SHIPPING, MIGRATORY, OFFSHORE, NOUSUALRESIDENCE).
        dwellings: Dwelling count, randomly adjusted by ABS.
        persons: Usual resident count, randomly adjusted by ABS.
    """

    mb_code_2021: str
    mb_category: str
    area_albers_sqkm: float | None
    dwellings: int
    persons: int


NumberedRow = tuple[int, Sequence[Any]]


def _text(value: Any) -> str:
    """Normalise a code-like cell to stripped text (integral numbers lose ``.0``)."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def _cell(row: Sequence[Any], index: int) -> Any:
    """Return ``row[index]``, or None when the row is shorter than the header."""
    return row[index] if index < len(row) else None


def _numbered_rows(sheet: ReadOnlyWorksheet) -> Iterator[NumberedRow]:
    sheet.reset_dimensions()
    # types-openpyxl types ReadOnlyWorksheet.iter_rows with a Worksheet self
    rows = sheet.iter_rows(values_only=True)  # type: ignore[misc]  # stub bug
    yield from enumerate(rows, start=1)


def _find_header(rows: Iterator[NumberedRow]) -> dict[str, int] | None:
    """Consume rows up to the one holding MB_CODE_2021; map its names to columns."""
    for _, row in rows:
        names = {
            _text(value).upper(): index
            for index, value in enumerate(row)
            if _text(value)
        }
        if MB_CODE_COLUMN in names:
            return names
    return None


def _require_columns(
    header: dict[str, int], required: Sequence[str], sheet_name: str
) -> dict[str, int]:
    columns: dict[str, int] = {}
    for name in required:
        if name.upper() not in header:
            raise AbsLayoutError(f"column {name} not found in sheet {sheet_name!r}")
        columns[name] = header[name.upper()]
    return columns


def _mb_code(row: Sequence[Any], column: int) -> str | None:
    """Return a valid Mesh Block code, or None at the end of the data block."""
    code = _text(_cell(row, column))
    return code if _MB_CODE_PATTERN.match(code) else None


def _require_block_ended(
    rows: Iterator[NumberedRow], column: int, sheet_name: str, data_rows: int
) -> None:
    """Fail when the data block was empty or more Mesh Block codes follow it.

    A blank or malformed row mid-sheet would otherwise truncate the sheet
    silently, so any later valid code means the layout is not as expected.
    """
    if data_rows == 0:
        raise AbsLayoutError(f"no Mesh Block rows under the header in {sheet_name!r}")
    for row_number, row in rows:
        code = _mb_code(row, column)
        if code is not None:
            raise AbsLayoutError(
                f"mesh block {code} follows the end of the data block (sheet "
                f"{sheet_name!r}, row {row_number}); a blank or malformed row "
                "would truncate the sheet"
            )


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _number(value: Any, column: str, sheet_name: str, row_number: int) -> float:
    where = f"column {column}, sheet {sheet_name!r}, row {row_number}"
    if value is None or isinstance(value, bool):
        raise AbsLayoutError(f"missing or non-numeric value in {where}: {value!r}")
    try:
        number = float(value.strip() if isinstance(value, str) else value)
    except (TypeError, ValueError) as err:
        raise AbsLayoutError(f"non-numeric value in {where}: {value!r}") from err
    if not math.isfinite(number):
        raise AbsLayoutError(f"non-finite value in {where}: {value!r}")
    return number


def read_mb_counts(path: Path | str, state_code: str) -> list[MbCount]:
    """Read Mesh Block counts for one state from every ``Table N`` sheet.

    Person is usual residents, and ABS randomly adjusts every count cell.
    The caller supplies ``state_code`` (S13b reads it from areas.toml); the
    allocation workbook carries no state field. Sheets other than
    ``Table N`` (Contents, Explanatory Notes) are skipped. The header row is
    found by its MB_CODE_2021 cell, not by row number, and a sheet's data
    block ends at the first blank or non-Mesh-Block-code row. A later valid
    code after that end, or a header with no data rows, raises.

    ABS leaves AREA_ALBERS_SQKM blank on the non-spatial categories SHIPPING,
    MIGRATORY, OFFSHORE and NOUSUALRESIDENCE; that gives an area of None, and
    a blank area on any other category raises. A blank Dwelling is accepted
    only on NOUSUALRESIDENCE and is stored as 0. Person is required on every
    row.

    Args:
        path: Counts workbook.
        state_code: State code as ABS prints it, such as ``"5"``.

    Returns:
        Counts for the state, sorted by Mesh Block code.

    Raises:
        AbsLayoutError: No Table sheet, a missing header or column, a sheet
            with no data rows, a Mesh Block code after the data block ended,
            a kept row with a non-numeric count (including a blank area or
            Dwelling outside the categories above), or a code repeated.
    """
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        counts: dict[str, MbCount] = {}
        table_sheets = 0
        for sheet in workbook.worksheets:
            if not isinstance(sheet, ReadOnlyWorksheet):
                continue
            if not _TABLE_SHEET_PATTERN.match(sheet.title):
                continue
            table_sheets += 1
            _read_counts_sheet(sheet, state_code, counts)
    finally:
        workbook.close()
    if table_sheets == 0:
        raise AbsLayoutError(f"no 'Table N' sheet found in {path}")
    return sorted(counts.values(), key=lambda count: count.mb_code_2021)


def _read_counts_sheet(
    sheet: ReadOnlyWorksheet, state_code: str, counts: dict[str, MbCount]
) -> None:
    name = sheet.title
    rows = _numbered_rows(sheet)
    header = _find_header(rows)
    if header is None:
        raise AbsLayoutError(f"header {MB_CODE_COLUMN} not found in sheet {name!r}")
    columns = _require_columns(header, COUNTS_COLUMNS, name)
    data_rows = 0
    for row_number, row in rows:
        code = _mb_code(row, columns[MB_CODE_COLUMN])
        if code is None:
            break
        data_rows += 1
        if _text(_cell(row, columns["State"])) != state_code:
            continue
        if code in counts:
            raise AbsLayoutError(
                f"mesh block {code} appears more than once (sheet {name!r}, "
                f"row {row_number})"
            )
        category = _text(_cell(row, columns["MB_CATEGORY_NAME_2021"]))
        area_cell = _cell(row, columns["AREA_ALBERS_SQKM"])
        area = (
            None
            if category in NON_SPATIAL_CATEGORIES and _is_blank(area_cell)
            else _number(area_cell, "AREA_ALBERS_SQKM", name, row_number)
        )
        dwelling_cell = _cell(row, columns["Dwelling"])
        dwelling = (
            0.0
            if category == NO_DWELLING_CATEGORY and _is_blank(dwelling_cell)
            else _number(dwelling_cell, "Dwelling", name, row_number)
        )
        counts[code] = MbCount(
            mb_code_2021=code,
            mb_category=category,
            area_albers_sqkm=area,
            dwellings=int(round(dwelling)),
            persons=int(
                round(
                    _number(_cell(row, columns["Person"]), "Person", name, row_number)
                )
            ),
        )
    _require_block_ended(rows, columns[MB_CODE_COLUMN], name, data_rows)


def _poa_text(value: Any, row_number: int) -> str:
    """Normalise a POA cell: numbers are zero-padded to four digits, text is kept."""
    if isinstance(value, bool) or value is None:
        raise AbsLayoutError(f"missing postal area code in row {row_number}")
    if isinstance(value, int | float):
        if not float(value).is_integer():
            raise AbsLayoutError(
                f"non-integral postal area code {value!r} in row {row_number}"
            )
        return f"{int(value):0{_POSTAL_AREA_WIDTH}d}"
    code = str(value).strip()
    if not code:
        raise AbsLayoutError(f"blank postal area code in row {row_number}")
    return code


def read_mb_poa(path: Path | str) -> dict[str, str]:
    """Read the Mesh Block to Postal Area allocation from the first sheet.

    The allocation workbook has no state field; filter by Mesh Block code
    against the counts for the state the caller supplied. Numeric POA cells
    are zero-padded to four digits (872 becomes ``"0872"``), text is kept
    as is, and the special codes 9494 and 9797 pass through unchanged.

    Args:
        path: Allocation workbook.

    Returns:
        Mapping of Mesh Block code to POA code.

    Raises:
        AbsLayoutError: Missing header or column, no data rows, a Mesh Block
            code after the data block ended, a blank POA code, or a code
            repeated.
    """
    workbook = load_workbook(path, read_only=True, data_only=True)
    try:
        sheet = workbook.worksheets[0]
        if not isinstance(sheet, ReadOnlyWorksheet):
            raise AbsLayoutError(f"first sheet of {path} is not a data sheet")
        return _read_poa_sheet(sheet)
    finally:
        workbook.close()


def _read_poa_sheet(sheet: ReadOnlyWorksheet) -> dict[str, str]:
    name = sheet.title
    rows = _numbered_rows(sheet)
    header = _find_header(rows)
    if header is None:
        raise AbsLayoutError(f"header {MB_CODE_COLUMN} not found in sheet {name!r}")
    columns = _require_columns(header, (MB_CODE_COLUMN, POA_CODE_COLUMN), name)
    allocation: dict[str, str] = {}
    for row_number, row in rows:
        code = _mb_code(row, columns[MB_CODE_COLUMN])
        if code is None:
            break
        if code in allocation:
            raise AbsLayoutError(
                f"mesh block {code} appears more than once (sheet {name!r}, "
                f"row {row_number})"
            )
        allocation[code] = _poa_text(_cell(row, columns[POA_CODE_COLUMN]), row_number)
    _require_block_ended(rows, columns[MB_CODE_COLUMN], name, len(allocation))
    return allocation
