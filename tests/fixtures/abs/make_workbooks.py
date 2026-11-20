"""Generate synthetic ABS-style workbooks used as parser test fixtures.

Usage: python make_workbooks.py [OUT_DIR]

The workbooks mimic the layout of the ABS 2021 Mesh Block counts and
Mesh Block to Postal Area allocation files. They contain invented data
only; no real ABS file is downloaded or embedded.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from openpyxl import Workbook
from openpyxl.cell import Cell
from openpyxl.worksheet.worksheet import Worksheet

COUNTS_HEADER = [
    "MB_CODE_2021",
    "MB_CATEGORY_NAME_2021",
    "AREA_ALBERS_SQKM",
    "Dwelling",
    "Person",
    "State",
]

CountsRow = tuple[str, str, float, int, int]

WA_ROWS: list[CountsRow] = [
    ("50000010000", "Residential", 0.0412, 12, 31),
    ("50000020000", "Residential", 0.1275, 9, 22),
    ("50000030000", "Commercial", 0.0338, 0, 0),
    ("50000040000", "Parkland", 12.5, 3, 7),
]
WA_STATE = "5"

VIC_ROWS: list[CountsRow] = [
    ("20000010000", "Residential", 0.05, 15, 40),
]
VIC_STATE = "2"

# (mb_code_2021, poa_code_2021, poa_name_2021, area_albers_sqkm)
ALLOCATION_ROWS: list[tuple[str, str, str, float]] = [
    ("50000010000", "0872", "0872", 0.0412),
    ("50000020000", "6430", "6430", 0.1275),
    ("50000030000", "6430", "6430", 0.0338),
    ("50000040000", "9797", "Migratory - Offshore - Shipping (WA)", 12.5),
]

ALLOCATION_HEADER = [
    "MB_CODE_2021",
    "POA_CODE_2021",
    "POA_NAME_2021",
    "AUS_CODE_2021",
    "AUS_NAME_2021",
    "AREA_ALBERS_SQKM",
    "ASGS_LOCI_URI_2021",
]

FOOTER_NOTE = (
    "Cells in this table have been randomly adjusted to avoid the release "
    "of confidential data."
)


def _text(ws: Worksheet, row: int, column: int, value: str) -> Cell:
    """Write ``value`` as an explicit string cell (keeps leading zeros)."""
    cell = ws.cell(row=row, column=column)
    cell.value = value
    cell.data_type = "s"
    return cell


def _write_table_sheet(
    ws: Worksheet,
    title: str,
    rows: Sequence[tuple[CountsRow, str]],
    *,
    header_row: int,
    blank_before_footer: bool,
    omit_columns: Sequence[str],
) -> None:
    keep = [i for i, name in enumerate(COUNTS_HEADER) if name not in omit_columns]
    ws.cell(row=1, column=1, value=title)
    if header_row > 3:
        ws.cell(row=3, column=1, value="Synthetic fixture; not real ABS data.")
    for col, i in enumerate(keep, start=1):
        _text(ws, header_row, col, COUNTS_HEADER[i])
    row = header_row
    for counts, state in rows:
        row += 1
        values: list[str | float | int] = [*counts, state]
        for col, i in enumerate(keep, start=1):
            if isinstance(values[i], str):
                _text(ws, row, col, str(values[i]))
            else:
                ws.cell(row=row, column=col, value=values[i])
    row += 2 if blank_before_footer else 1
    _text(ws, row, 1, FOOTER_NOTE)


def write_counts_workbook(
    path: Path,
    *,
    header_row: int = 7,
    move_wa_row_to_table_2: bool = False,
    blank_before_footer: bool = True,
    omit_columns: Sequence[str] = (),
) -> None:
    """Write the synthetic Mesh Block counts workbook to ``path``."""
    wa = [(r, WA_STATE) for r in WA_ROWS]
    vic = [(r, VIC_STATE) for r in VIC_ROWS]
    if move_wa_row_to_table_2:
        vic.append(wa.pop())

    wb = Workbook(write_only=False)
    contents = wb.active
    assert contents is not None
    contents.title = "Contents"
    contents.cell(row=1, column=1, value="Mesh Block Counts, 2021")
    contents.cell(row=3, column=1, value="Table 2 Mesh Block Counts, Victoria")
    contents.cell(row=4, column=1, value="Table 5 Mesh Block Counts, Western Australia")

    for name, title, rows in (
        ("Table 5", "Table 5 Mesh Block Counts, Western Australia", wa),
        ("Table 2", "Table 2 Mesh Block Counts, Victoria", vic),
    ):
        _write_table_sheet(
            wb.create_sheet(name),
            title,
            rows,
            header_row=header_row,
            blank_before_footer=blank_before_footer,
            omit_columns=omit_columns,
        )
    wb.save(path)


def write_allocation_workbook(path: Path) -> None:
    """Write the synthetic Mesh Block to Postal Area allocation workbook."""
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "MB_POA_2021"
    for col, name in enumerate(ALLOCATION_HEADER, start=1):
        _text(ws, 1, col, name)
    for row, (mb, poa, poa_name, area) in enumerate(ALLOCATION_ROWS, start=2):
        _text(ws, row, 1, mb)
        _text(ws, row, 2, poa)
        _text(ws, row, 3, poa_name)
        _text(ws, row, 4, "AUS")
        _text(ws, row, 5, "Australia")
        ws.cell(row=row, column=6, value=area)
        _text(
            ws,
            row,
            7,
            f"https://linked.data.gov.au/dataset/asgsed3/MB/2021/{mb}",
        )
    wb.save(path)


def write_fixtures(out_dir: Path) -> tuple[Path, Path]:
    """Write both default fixture workbooks into ``out_dir``."""
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = out_dir / "abs_mb_counts_2021.xlsx"
    allocation = out_dir / "abs_mb_poa_2021.xlsx"
    write_counts_workbook(counts)
    write_allocation_workbook(allocation)
    return counts, allocation


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "out_dir",
        nargs="?",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="output directory (default: the directory of this script)",
    )
    args = parser.parse_args(argv)
    for path in write_fixtures(args.out_dir):
        print(f"wrote {path.name}")


if __name__ == "__main__":
    main()
