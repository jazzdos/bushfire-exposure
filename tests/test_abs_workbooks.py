"""Tests for the ABS workbook parsers, run against synthetic fixtures."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from openpyxl import Workbook

from fire_exposure.sources.abs_workbooks import (
    AbsLayoutError,
    MbCount,
    read_mb_counts,
    read_mb_poa,
)

FIXTURES = Path(__file__).parent / "fixtures" / "abs"
COUNTS_FIXTURE = FIXTURES / "abs_mb_counts_2021.xlsx"
POA_FIXTURE = FIXTURES / "abs_mb_poa_2021.xlsx"

EXPECTED_WA = [
    MbCount("50000010000", "Residential", 0.0412, 12, 31),
    MbCount("50000020000", "Residential", 0.1275, 9, 22),
    MbCount("50000030000", "Commercial", 0.0338, 0, 0),
    MbCount("50000040000", "Parkland", 12.5, 3, 7),
]
EXPECTED_POA = {
    "50000010000": "0872",
    "50000020000": "6430",
    "50000030000": "6430",
    "50000040000": "9797",
}
COUNTS_HEADER = [
    "MB_CODE_2021",
    "MB_CATEGORY_NAME_2021",
    "AREA_ALBERS_SQKM",
    "Dwelling",
    "Person",
    "State",
]


def _load_generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "make_workbooks", FIXTURES / "make_workbooks.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = _load_generator()


def _write_sheets(path: Path, sheets: dict[str, Sequence[Sequence[Any]]]) -> Path:
    """Write a workbook with one sheet per entry, rows written as given."""
    workbook = Workbook()
    first = workbook.active
    assert first is not None
    for index, (name, rows) in enumerate(sheets.items()):
        sheet = first if index == 0 else workbook.create_sheet()
        sheet.title = name
        for row in rows:
            sheet.append(list(row))
    workbook.save(path)
    return path


def _counts_row(
    code: str = "50000010000", dwelling: Any = 12, state: Any = "5"
) -> list[Any]:
    return [code, "Residential", 0.04, dwelling, 31, state]


def test_read_mb_counts_returns_western_australia_rows_from_fixture() -> None:
    result = read_mb_counts(COUNTS_FIXTURE, "5")
    assert result == EXPECTED_WA
    assert not any(count.mb_code_2021.startswith("2") for count in result)


def test_read_mb_counts_state_two_returns_only_victorian_row() -> None:
    assert read_mb_counts(COUNTS_FIXTURE, "2") == [
        MbCount("20000010000", "Residential", 0.05, 15, 40)
    ]


def test_read_mb_counts_finds_row_moved_to_another_table_sheet(
    tmp_path: Path,
) -> None:
    path = tmp_path / "moved.xlsx"
    GENERATOR.write_counts_workbook(path, move_wa_row_to_table_2=True)
    assert read_mb_counts(path, "5") == EXPECTED_WA


@pytest.mark.parametrize("blank_before_footer", [True, False])
def test_read_mb_counts_finds_shifted_header_and_ignores_footer(
    tmp_path: Path, blank_before_footer: bool
) -> None:
    path = tmp_path / "shifted.xlsx"
    GENERATOR.write_counts_workbook(
        path, header_row=9, blank_before_footer=blank_before_footer
    )
    assert read_mb_counts(path, "5") == EXPECTED_WA


def test_parsed_codes_are_text_and_keep_leading_zero() -> None:
    counts = read_mb_counts(COUNTS_FIXTURE, "5")
    assert all(isinstance(count.mb_code_2021, str) for count in counts)
    allocation = read_mb_poa(POA_FIXTURE)
    assert all(
        isinstance(code, str) and isinstance(poa, str)
        for code, poa in allocation.items()
    )
    assert allocation["50000010000"] == "0872"


def test_read_mb_counts_raises_when_dwelling_column_is_missing(
    tmp_path: Path,
) -> None:
    path = tmp_path / "no_dwelling.xlsx"
    GENERATOR.write_counts_workbook(path, omit_columns=("Dwelling",))
    with pytest.raises(AbsLayoutError, match="Dwelling") as excinfo:
        read_mb_counts(path, "5")
    assert "Dwelling" in str(excinfo.value)


def test_read_mb_counts_raises_when_table_sheet_has_no_header(
    tmp_path: Path,
) -> None:
    path = _write_sheets(
        tmp_path / "no_header.xlsx",
        {"Table 1": [["nothing"], ["to see here"]]},
    )
    with pytest.raises(AbsLayoutError, match="MB_CODE_2021"):
        read_mb_counts(path, "5")


def test_read_mb_counts_raises_when_workbook_has_no_table_sheet(
    tmp_path: Path,
) -> None:
    path = _write_sheets(tmp_path / "contents_only.xlsx", {"Contents": [["hello"]]})
    with pytest.raises(AbsLayoutError):
        read_mb_counts(path, "5")


def test_numeric_state_and_postal_area_cells_are_normalised(tmp_path: Path) -> None:
    counts = _write_sheets(
        tmp_path / "numeric_counts.xlsx",
        {"Table 1": [COUNTS_HEADER, _counts_row(state=5)]},
    )
    assert read_mb_counts(counts, "5") == [
        MbCount("50000010000", "Residential", 0.04, 12, 31)
    ]
    allocation = _write_sheets(
        tmp_path / "numeric_poa.xlsx",
        {"Sheet": [["MB_CODE_2021", "POA_CODE_2021"], ["50000010000", 872]]},
    )
    assert read_mb_poa(allocation) == {"50000010000": "0872"}


def test_read_mb_poa_pads_integral_float_postal_area(tmp_path: Path) -> None:
    allocation = _write_sheets(
        tmp_path / "float_poa.xlsx",
        {"Sheet": [["MB_CODE_2021", "POA_CODE_2021"], ["50000010000", 872.0]]},
    )
    assert read_mb_poa(allocation) == {"50000010000": "0872"}


def test_read_mb_counts_raises_on_duplicate_mesh_block_across_sheets(
    tmp_path: Path,
) -> None:
    path = _write_sheets(
        tmp_path / "duplicate.xlsx",
        {
            "Table 1": [COUNTS_HEADER, _counts_row()],
            "Table 2": [COUNTS_HEADER, _counts_row()],
        },
    )
    with pytest.raises(AbsLayoutError, match="50000010000"):
        read_mb_counts(path, "5")


@pytest.mark.parametrize("bad_dwelling", ["n/a", None], ids=["text", "blank"])
def test_read_mb_counts_raises_naming_sheet_on_unusable_dwelling(
    tmp_path: Path, bad_dwelling: Any
) -> None:
    path = _write_sheets(
        tmp_path / "bad_number.xlsx",
        {"Table 7": [COUNTS_HEADER, _counts_row(dwelling=bad_dwelling)]},
    )
    with pytest.raises(AbsLayoutError, match="Table 7"):
        read_mb_counts(path, "5")


def test_read_mb_counts_does_not_parse_numbers_of_other_states(
    tmp_path: Path,
) -> None:
    path = _write_sheets(
        tmp_path / "other_state.xlsx",
        {
            "Table 1": [
                COUNTS_HEADER,
                _counts_row(code="20000010000", dwelling="n/a", state="2"),
                _counts_row(),
            ]
        },
    )
    assert [count.mb_code_2021 for count in read_mb_counts(path, "5")] == [
        "50000010000"
    ]


def test_read_mb_poa_returns_allocation_from_fixture() -> None:
    allocation = read_mb_poa(POA_FIXTURE)
    assert allocation == EXPECTED_POA
    assert allocation["50000040000"] == "9797"


def test_read_mb_poa_raises_when_postal_area_column_is_missing(
    tmp_path: Path,
) -> None:
    path = _write_sheets(
        tmp_path / "no_poa.xlsx",
        {"Sheet": [["MB_CODE_2021", "OTHER"], ["50000010000", "0872"]]},
    )
    with pytest.raises(AbsLayoutError, match="POA_CODE_2021"):
        read_mb_poa(path)


def test_read_mb_poa_raises_on_duplicate_mesh_block(tmp_path: Path) -> None:
    path = _write_sheets(
        tmp_path / "duplicate_poa.xlsx",
        {
            "Sheet": [
                ["MB_CODE_2021", "POA_CODE_2021"],
                ["50000010000", "0872"],
                ["50000010000", "6430"],
            ]
        },
    )
    with pytest.raises(AbsLayoutError, match="50000010000"):
        read_mb_poa(path)


def test_regenerated_fixtures_parse_identically_to_committed_fixtures(
    tmp_path: Path,
) -> None:
    subprocess.run(
        [sys.executable, str(FIXTURES / "make_workbooks.py"), str(tmp_path)],
        check=True,
    )
    counts = tmp_path / "abs_mb_counts_2021.xlsx"
    allocation = tmp_path / "abs_mb_poa_2021.xlsx"
    assert read_mb_counts(counts, "5") == read_mb_counts(COUNTS_FIXTURE, "5")
    assert read_mb_poa(allocation) == read_mb_poa(POA_FIXTURE)


@pytest.mark.parametrize(
    "gap_row",
    [[None], ["footer text", "", "", "", "", ""]],
    ids=["blank", "text"],
)
def test_read_mb_counts_raises_on_mesh_block_after_blank_or_malformed_row(
    tmp_path: Path, gap_row: list[Any]
) -> None:
    path = _write_sheets(
        tmp_path / "gap.xlsx",
        {
            "Table 1": [
                COUNTS_HEADER,
                _counts_row("50000010000"),
                gap_row,
                _counts_row("50000020000"),
            ]
        },
    )
    with pytest.raises(AbsLayoutError, match="50000020000"):
        read_mb_counts(path, "5")


def test_read_mb_counts_raises_when_blank_row_follows_header(tmp_path: Path) -> None:
    path = _write_sheets(
        tmp_path / "blank_after_header.xlsx",
        {"Table 1": [COUNTS_HEADER, [None], _counts_row("50000010000")]},
    )
    with pytest.raises(AbsLayoutError, match="no Mesh Block rows"):
        read_mb_counts(path, "5")


def test_read_mb_counts_raises_when_header_has_no_data_rows(tmp_path: Path) -> None:
    path = _write_sheets(tmp_path / "empty.xlsx", {"Table 1": [COUNTS_HEADER]})
    with pytest.raises(AbsLayoutError, match="no Mesh Block rows"):
        read_mb_counts(path, "5")


def test_read_mb_poa_raises_on_mesh_block_after_blank_row(tmp_path: Path) -> None:
    path = _write_sheets(
        tmp_path / "poa_gap.xlsx",
        {
            "Sheet": [
                ["MB_CODE_2021", "POA_CODE_2021"],
                ["50000010000", "0872"],
                [None],
                ["50000020000", "6430"],
            ]
        },
    )
    with pytest.raises(AbsLayoutError, match="50000020000"):
        read_mb_poa(path)


def test_read_mb_poa_raises_when_header_has_no_data_rows(tmp_path: Path) -> None:
    path = _write_sheets(
        tmp_path / "poa_empty.xlsx",
        {"Sheet": [["MB_CODE_2021", "POA_CODE_2021"]]},
    )
    with pytest.raises(AbsLayoutError, match="no Mesh Block rows"):
        read_mb_poa(path)


NON_SPATIAL = ["SHIPPING", "MIGRATORY", "OFFSHORE", "NOUSUALRESIDENCE"]
REAL_FOOTER = [
    [None],
    [
        "Cells in this table have been randomly adjusted to avoid the release of "
        "confidential data."
    ],
    [None],
    ["© Commonwealth of Australia 2022"],
]


def _category_row(
    category: str,
    area: Any = None,
    dwelling: Any = 0,
    person: Any = 5,
    code: str = "50000010000",
) -> list[Any]:
    return [code, category, area, dwelling, person, 5]


def _table_5(tmp_path: Path, *data_rows: Sequence[Any], footer: bool = False) -> Path:
    padding: list[list[Any]] = [[None] for _ in range(6)]
    rows = [*padding, COUNTS_HEADER, *data_rows, *(REAL_FOOTER if footer else [])]
    return _write_sheets(tmp_path / "table5.xlsx", {"Table 5": rows})


def test_read_mb_counts_accepts_non_spatial_rows_with_blank_cells_and_real_footer(
    tmp_path: Path,
) -> None:
    path = _table_5(
        tmp_path,
        _category_row("Residential", 0.04, 12, 31, "50000010000"),
        _category_row("SHIPPING", None, 0, 0, "50000020000"),
        _category_row("MIGRATORY", None, 0, 0, "50000030000"),
        _category_row("OFFSHORE", None, 0, 0, "50000040000"),
        _category_row("NOUSUALRESIDENCE", None, None, 8055, "50000009499"),
        footer=True,
    )
    assert read_mb_counts(path, "5") == [
        MbCount("50000009499", "NOUSUALRESIDENCE", None, 0, 8055),
        MbCount("50000010000", "Residential", 0.04, 12, 31),
        MbCount("50000020000", "SHIPPING", None, 0, 0),
        MbCount("50000030000", "MIGRATORY", None, 0, 0),
        MbCount("50000040000", "OFFSHORE", None, 0, 0),
    ]


@pytest.mark.parametrize("blank", [None, "   "], ids=["none", "whitespace"])
@pytest.mark.parametrize("category", NON_SPATIAL)
def test_blank_area_is_accepted_on_non_spatial_categories(
    tmp_path: Path, category: str, blank: Any
) -> None:
    path = _table_5(tmp_path, _category_row(category, blank, 0, 5))
    [count] = read_mb_counts(path, "5")
    assert count.area_albers_sqkm is None


@pytest.mark.parametrize(
    "bad_area", [None, "   ", "n/a"], ids=["none", "blank", "text"]
)
def test_bad_area_on_residential_raises(tmp_path: Path, bad_area: Any) -> None:
    path = _table_5(tmp_path, _category_row("Residential", bad_area, 12, 31))
    with pytest.raises(AbsLayoutError, match=r"AREA_ALBERS_SQKM.*Table 5"):
        read_mb_counts(path, "5")


def test_text_area_on_non_spatial_category_raises(tmp_path: Path) -> None:
    path = _table_5(tmp_path, _category_row("SHIPPING", "n/a", 0, 0))
    with pytest.raises(AbsLayoutError, match=r"AREA_ALBERS_SQKM.*Table 5"):
        read_mb_counts(path, "5")


@pytest.mark.parametrize(
    "bad_dwelling", [None, "   ", "n/a"], ids=["none", "blank", "text"]
)
@pytest.mark.parametrize(
    "category", ["SHIPPING", "MIGRATORY", "OFFSHORE", "Residential"]
)
def test_bad_dwelling_raises_except_on_no_usual_residence(
    tmp_path: Path, category: str, bad_dwelling: Any
) -> None:
    area = 0.04 if category == "Residential" else None
    path = _table_5(tmp_path, _category_row(category, area, bad_dwelling, 5))
    with pytest.raises(AbsLayoutError, match=r"Dwelling.*Table 5"):
        read_mb_counts(path, "5")


def test_text_dwelling_on_no_usual_residence_raises(tmp_path: Path) -> None:
    path = _table_5(tmp_path, _category_row("NOUSUALRESIDENCE", None, "n/a", 5))
    with pytest.raises(AbsLayoutError, match=r"Dwelling.*Table 5"):
        read_mb_counts(path, "5")


@pytest.mark.parametrize("blank", [None, "   "], ids=["none", "whitespace"])
def test_blank_dwelling_on_no_usual_residence_is_stored_as_zero(
    tmp_path: Path, blank: Any
) -> None:
    path = _table_5(tmp_path, _category_row("NOUSUALRESIDENCE", None, blank, 8055))
    [count] = read_mb_counts(path, "5")
    assert count.dwellings == 0
    assert count.persons == 8055


@pytest.mark.parametrize("category", ["Residential", "NOUSUALRESIDENCE"])
def test_blank_person_raises_on_every_category(tmp_path: Path, category: str) -> None:
    area = 0.04 if category == "Residential" else None
    path = _table_5(tmp_path, _category_row(category, area, 12, None))
    with pytest.raises(AbsLayoutError, match=r"Person.*Table 5"):
        read_mb_counts(path, "5")
