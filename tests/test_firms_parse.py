"""Tests for the FIRMS area CSV parser. No network."""

from __future__ import annotations

import csv
import dataclasses
import io
import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from fire_exposure.sources.firms_parse import (
    FirmsRowError,
    FirmsSchemaError,
    Hotspot,
    hotspot_id,
    parse_hotspots,
    required_columns,
)

FIXTURES = Path(__file__).parent / "fixtures" / "firms"
SP = "viirs_noaa20_sp.csv"
NRT = "viirs_noaa20_nrt.csv"
MODIS = "modis_sp.csv"
SOURCES = {SP: "VIIRS_NOAA20_SP", NRT: "VIIRS_NOAA20_NRT", MODIS: "MODIS_SP"}


def read(name: str) -> str:
    return (FIXTURES / name).read_text()


def readme_table() -> dict[str, tuple[int, str]]:
    pattern = re.compile(
        r"^\|\s*(\S+\.csv)\s*\|[^|]*\|[^|]*\|\s*(\d+)\s*\|\s*(\d{4}-\d{2}-\d{2})\s*\|$",
        re.MULTILINE,
    )
    text = (FIXTURES / "README.md").read_text()
    return {m[1]: (int(m[2]), m[3]) for m in pattern.finditer(text)}


def csv_text(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def make_csv(source: str, **overrides: str) -> str:
    """One-row CSV for `source` with plausible values, overridable by column."""
    values = {
        "latitude": "-32.0",
        "longitude": "116.0",
        "scan": "0.5",
        "track": "0.5",
        "acq_date": "2020-01-02",
        "acq_time": "1405",
        "satellite": "N20",
        "instrument": "MODIS" if source.startswith("MODIS") else "VIIRS",
        "confidence": "50" if source.startswith("MODIS") else "n",
        "version": "2",
        "frp": "1.5",
        "daynight": "D",
        "bright_ti4": "330.0",
        "bright_ti5": "300.0",
        "brightness": "330.0",
        "bright_t31": "300.0",
        "type": "0",
    }
    values.update(overrides)
    cols = required_columns(source)
    return csv_text([list(cols), [values[c] for c in cols]])


def drop_column(text: str, column: str) -> str:
    rows = list(csv.reader(text.splitlines()))
    idx = rows[0].index(column)
    return csv_text([[v for i, v in enumerate(r) if i != idx] for r in rows])


def test_fixture_row_counts_and_single_date_match_readme() -> None:
    table = readme_table()
    assert set(table) == set(SOURCES)
    for name, source in SOURCES.items():
        rows, date = table[name]
        spots = parse_hotspots(source, read(name))
        assert len(spots) == rows
        assert {h.acquired_at.date().isoformat() for h in spots} == {date}


def test_column_order_does_not_matter() -> None:
    original = read(SP)
    reversed_rows = [r[::-1] for r in csv.reader(original.splitlines())]
    assert parse_hotspots("VIIRS_NOAA20_SP", csv_text(reversed_rows)) == (
        parse_hotspots("VIIRS_NOAA20_SP", original)
    )


def test_hotspot_id_pinned_for_first_sp_fixture_row() -> None:
    first = parse_hotspots("VIIRS_NOAA20_SP", read(SP))[0]
    assert first.hotspot_id == "8137c1bc21f5befe7c72804f453ff3b70bb36294"
    assert len(first.hotspot_id) == 40


T0 = datetime(2016, 1, 6, 6, 30, 12, tzinfo=UTC)


def test_hotspot_id_rounds_to_five_decimals() -> None:
    def ident(lon: float) -> str:
        return hotspot_id(
            lon=lon, lat=-32.96, acquired_at=T0, instrument="VIIRS", satellite="N"
        )

    assert ident(115.123451) == ident(115.123449)
    assert ident(115.123445) != ident(115.123455)


def test_hotspot_id_is_stable_and_discriminating() -> None:
    def ident(
        lon: float = 115.9,
        t: datetime = T0,
        instrument: str = "VIIRS",
        satellite: str = "N",
    ) -> str:
        return hotspot_id(
            lon=lon,
            lat=-32.96,
            acquired_at=t,
            instrument=instrument,
            satellite=satellite,
        )

    base = ident()
    assert ident(t=T0.replace(second=59)) == base  # same minute
    assert ident(lon=115.91) != base  # moved pixel
    assert ident(instrument="viirs") == base  # instrument case
    assert ident(satellite="N20") != base  # different satellite
    assert ident(t=T0.replace(minute=31)) != base  # different minute


def test_missing_column_is_named() -> None:
    with pytest.raises(FirmsSchemaError) as exc:
        parse_hotspots("VIIRS_NOAA20_SP", drop_column(read(SP), "frp"))
    assert "frp" in str(exc.value)


def test_all_missing_columns_are_named_sorted() -> None:
    text = drop_column(drop_column(read(SP), "frp"), "scan")
    with pytest.raises(FirmsSchemaError) as exc:
        parse_hotspots("VIIRS_NOAA20_SP", text)
    assert "frp, scan" in str(exc.value)


def test_nrt_header_against_sp_source_reports_type() -> None:
    with pytest.raises(FirmsSchemaError) as exc:
        parse_hotspots("VIIRS_NOAA20_SP", read(NRT))
    assert "type" in str(exc.value)


def test_empty_text_is_a_schema_error() -> None:
    with pytest.raises(FirmsSchemaError):
        parse_hotspots("VIIRS_NOAA20_SP", "")


def test_header_only_returns_empty_list() -> None:
    header = ",".join(required_columns("VIIRS_NOAA20_SP")) + "\n"
    assert parse_hotspots("VIIRS_NOAA20_SP", header) == []


def test_blank_lines_are_skipped() -> None:
    text = make_csv("VIIRS_NOAA20_SP")
    assert len(parse_hotspots("VIIRS_NOAA20_SP", text + "\n\n")) == 1


def test_extra_columns_are_ignored() -> None:
    rows = list(csv.reader(make_csv("MODIS_SP").splitlines()))
    rows[0].append("_product")
    rows[1].append("x")
    assert len(parse_hotspots("MODIS_SP", csv_text(rows))) == 1


@pytest.mark.parametrize(
    ("raw", "pct"),
    [("l", 25.0), ("n", 50.0), ("h", 90.0), ("H", 90.0), (" n ", 50.0)],
)
def test_viirs_confidence_categories(raw: str, pct: float) -> None:
    (h,) = parse_hotspots(
        "VIIRS_NOAA20_SP", make_csv("VIIRS_NOAA20_SP", confidence=raw)
    )
    assert h.confidence_pct == pct
    assert h.confidence_raw == raw


def test_viirs_unknown_confidence_raises() -> None:
    with pytest.raises(FirmsRowError, match="confidence"):
        parse_hotspots("VIIRS_NOAA20_SP", make_csv("VIIRS_NOAA20_SP", confidence="x"))


def test_modis_confidence_numeric_and_range() -> None:
    (h,) = parse_hotspots("MODIS_SP", make_csv("MODIS_SP", confidence="82"))
    assert h.confidence_pct == 82.0
    assert h.confidence_raw == "82"
    with pytest.raises(FirmsRowError, match="confidence"):
        parse_hotspots("MODIS_SP", make_csv("MODIS_SP", confidence="101"))


@pytest.mark.parametrize(
    ("raw", "hhmm"), [("5", (0, 5)), ("105", (1, 5)), ("1405", (14, 5))]
)
def test_acq_time_padding(raw: str, hhmm: tuple[int, int]) -> None:
    (h,) = parse_hotspots("VIIRS_NOAA20_SP", make_csv("VIIRS_NOAA20_SP", acq_time=raw))
    assert h.acquired_at == datetime(2020, 1, 2, *hhmm, tzinfo=UTC)
    assert h.acquired_at.tzinfo is UTC


@pytest.mark.parametrize("raw", ["2460", "2400", "12345", "ab", ""])
def test_bad_acq_time_raises_with_line_and_column(raw: str) -> None:
    with pytest.raises(FirmsRowError, match=r"line 2.*acq_time"):
        parse_hotspots("VIIRS_NOAA20_SP", make_csv("VIIRS_NOAA20_SP", acq_time=raw))


def test_instrument_must_match_source_family() -> None:
    with pytest.raises(FirmsRowError, match="instrument"):
        parse_hotspots("MODIS_SP", make_csv("MODIS_SP", instrument="VIIRS"))


def test_satellite_spelling_is_not_validated() -> None:
    (h,) = parse_hotspots("MODIS_SP", make_csv("MODIS_SP", satellite="whatever"))
    assert h.satellite == "whatever"


def test_sp_fixture_values() -> None:
    spots = parse_hotspots("VIIRS_NOAA20_SP", read(SP))
    assert all(isinstance(h.type, int) for h in spots)
    assert {h.type for h in spots} == {0, 2, 3}
    assert {h.version for h in spots} == {"2"}


def test_nrt_fixture_values() -> None:
    spots = parse_hotspots("VIIRS_NOAA20_NRT", read(NRT))
    assert all(h.type is None for h in spots)
    assert {h.version for h in spots} == {"2.0NRT"}
    assert {h.satellite for h in spots} == {"N20"}
    assert {h.instrument for h in spots} == {"VIIRS"}


def test_modis_fixture_values() -> None:
    spots = parse_hotspots("MODIS_SP", read(MODIS))
    for h in spots:
        assert h.instrument == "MODIS"
        assert isinstance(h.type, int)
        assert 0 <= h.confidence_pct <= 100
        assert h.confidence_pct == float(h.confidence_raw)


def test_hotspot_is_frozen() -> None:
    h = parse_hotspots("VIIRS_NOAA20_SP", read(SP))[0]
    with pytest.raises(dataclasses.FrozenInstanceError):
        h.lon = 0.0  # type: ignore[misc]


def test_hotspot_field_order() -> None:
    assert [f.name for f in dataclasses.fields(Hotspot)] == [
        "lon", "lat", "acquired_at", "instrument", "satellite", "confidence_pct",
        "confidence_raw", "frp", "scan", "track", "daynight", "version", "type",
        "bright_ti4", "bright_ti5", "brightness", "bright_t31", "hotspot_id",
    ]  # fmt: skip


def csv_cells(text: str) -> list[dict[str, str]]:
    return list(csv.DictReader(text.splitlines()))


@pytest.mark.parametrize(
    ("source", "name"), [("VIIRS_NOAA20_NRT", NRT), ("VIIRS_NOAA20_SP", SP)]
)
def test_viirs_fixtures_brightness(source: str, name: str) -> None:
    text = read(name)
    spots = parse_hotspots(source, text)
    cells = csv_cells(text)
    assert spots and len(spots) == len(cells)
    for spot, cell in zip(spots, cells, strict=True):
        assert spot.bright_ti4 == float(cell["bright_ti4"])
        assert spot.bright_ti5 == float(cell["bright_ti5"])
        assert spot.brightness is None
        assert spot.bright_t31 is None


def test_modis_fixture_brightness() -> None:
    text = read(MODIS)
    spots = parse_hotspots("MODIS_SP", text)
    cells = csv_cells(text)
    assert spots and len(spots) == len(cells)
    for spot, cell in zip(spots, cells, strict=True):
        assert spot.brightness == float(cell["brightness"])
        assert spot.bright_t31 == float(cell["bright_t31"])
        assert spot.bright_ti4 is None
        assert spot.bright_ti5 is None


@pytest.mark.parametrize(
    ("source", "column"),
    [
        ("VIIRS_NOAA20_SP", "bright_ti4"),
        ("VIIRS_NOAA20_SP", "bright_ti5"),
        ("MODIS_SP", "brightness"),
        ("MODIS_SP", "bright_t31"),
    ],
)
def test_bad_brightness_cell_raises(source: str, column: str) -> None:
    with pytest.raises(FirmsRowError) as info:
        parse_hotspots(source, make_csv(source, **{column: "hot"}))
    assert "line 2" in str(info.value)
    assert column in str(info.value)


def test_unknown_source_raises_value_error() -> None:
    with pytest.raises(ValueError):
        required_columns("VIIRS_NOAA20_XYZ")
    with pytest.raises(ValueError):
        parse_hotspots("NOPE", "")


def test_required_columns() -> None:
    sp = required_columns("VIIRS_NOAA20_SP")
    assert "type" in sp and "bright_ti4" in sp and "bright_ti5" in sp
    modis_nrt = required_columns("MODIS_NRT")
    assert "type" not in modis_nrt
    assert "bright_t31" in modis_nrt and "brightness" in modis_nrt
    assert "bright_ti4" not in modis_nrt


def test_parse_without_trailing_newline_matches_with_it() -> None:
    text = read(NRT)
    assert text.endswith("\n")
    stripped = text.rstrip("\n")
    assert parse_hotspots(SOURCES[NRT], stripped) == parse_hotspots(SOURCES[NRT], text)
