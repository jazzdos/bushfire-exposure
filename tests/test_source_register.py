"""Tests for fire_exposure.source_register. Every test writes under tmp_path."""

from pathlib import Path

import pytest

from fire_exposure.source_register import (
    HEADER,
    SEPARATOR,
    SourceRow,
    read_rows,
    upsert,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
TRACKED = REPO_ROOT / "data" / "SOURCES.md"

PROSE = "A row is added here before a source is first used.\n"
FAKE_KEY = "FAKEKEY1234567890"


def make_row(dataset: str = "ds one", **overrides: str) -> SourceRow:
    fields = {
        "dataset": dataset,
        "url": "`https://example.org/data/one.csv`",
        "licence": "CC BY 4.0",
        "attribution": "Example Org",
        "crs": "EPSG:4326",
        "retrieved": "2026-11-20",
        "sha256": "aa" * 32,
        "redistribute_public": "yes",
    }
    fields.update(overrides)
    return SourceRow(**fields)


def seed(path: Path, rows: list[SourceRow], prose: str = PROSE) -> str:
    text = "# Data sources\n\n" + HEADER + "\n" + SEPARATOR + "\n"
    text += "".join(row.to_line() + "\n" for row in rows)
    text += "\n" + prose
    path.write_text(text, encoding="utf-8")
    return text


def test_upsert_creates_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    row = make_row()
    assert upsert(path, row) is True
    assert path.read_text(encoding="utf-8") == (
        f"# Data sources\n\n{HEADER}\n{SEPARATOR}\n{row.to_line()}\n"
    )


def test_upsert_same_row_twice_is_byte_identical(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    row = make_row()
    assert upsert(path, row) is True
    first = path.read_bytes()
    assert upsert(path, row) is False
    assert path.read_bytes() == first


def test_new_dataset_appends_after_last_row(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    one, two = make_row("ds one"), make_row("ds two")
    before = seed(path, [one])
    assert upsert(path, two) is True
    head, _, tail = before.partition("\n\n" + PROSE)
    assert path.read_text(encoding="utf-8") == f"{head}\n{two.to_line()}\n\n{PROSE}"
    assert tail == ""


def test_changed_sha256_replaces_only_that_line(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    one, two, three = make_row("ds one"), make_row("ds two"), make_row("ds three")
    before = seed(path, [one, two, three])
    changed = make_row("ds two", sha256="bb" * 32)
    assert upsert(path, changed) is True
    expected = before.replace(two.to_line(), changed.to_line())
    assert expected != before
    assert path.read_text(encoding="utf-8") == expected


def test_replace_keeps_original_line_ending(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    one = make_row("ds one")
    before = seed(path, [one]).replace(one.to_line() + "\n", one.to_line() + "\r\n")
    path.write_bytes(before.encode("utf-8"))
    changed = make_row("ds one", licence="CC0")
    assert upsert(path, changed) is True
    assert path.read_bytes() == before.replace(one.to_line(), changed.to_line()).encode(
        "utf-8"
    )


def test_tracked_register_round_trips_unchanged(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text(TRACKED.read_text(encoding="utf-8"), encoding="utf-8")
    before = path.read_bytes()
    rows = read_rows(path)
    assert rows
    assert "<MAP_KEY>" in rows[0].url
    assert upsert(path, rows[0]) is False
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "url",
    [
        f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/{FAKE_KEY}/VIIRS_SNPP_NRT/1/2026-11-20",
        "https://example.org/data.csv?key=abc123",
        "https://example.org/data.csv?map_key=abc123",
        "https://example.org/data.csv?a=1&token=abc123",
        f"https://firms.modaps.eosdis.nasa.gov/api/area/csv/<{FAKE_KEY}>/VIIRS_SNPP_NRT/1/2026-11-20",
        "https://example.org/data.csv?map_key=***",
        "https://example.org/data.csv?map_key=<MAP_KEY>",
    ],
)
def test_real_looking_key_is_refused(tmp_path: Path, url: str) -> None:
    path = tmp_path / "SOURCES.md"
    seed(path, [make_row()])
    before = path.read_bytes()
    with pytest.raises(ValueError) as excinfo:
        upsert(path, make_row("ds key", url=f"`{url}`"))
    message = str(excinfo.value)
    assert FAKE_KEY not in message
    assert "abc123" not in message
    assert path.read_bytes() == before


@pytest.mark.parametrize(
    "url",
    [
        "https://example.org/data.csv?key=",
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/<MAP_KEY>/VIIRS_SNPP_NRT/1/2026-11-20",
        "https://firms.modaps.eosdis.nasa.gov/api/area/csv/***/VIIRS_SNPP_NRT/1/2026-11-20",
    ],
)
def test_empty_or_masked_key_is_accepted(tmp_path: Path, url: str) -> None:
    path = tmp_path / "SOURCES.md"
    assert upsert(path, make_row(url=url)) is True


@pytest.mark.parametrize("bad", ["a | b", "a\nb", "a\rb"])
def test_cell_with_pipe_or_newline_is_refused(tmp_path: Path, bad: str) -> None:
    path = tmp_path / "SOURCES.md"
    seed(path, [make_row()])
    before = path.read_bytes()
    with pytest.raises(ValueError):
        upsert(path, make_row("ds two", licence=bad))
    assert path.read_bytes() == before


def test_empty_dataset_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    with pytest.raises(ValueError):
        upsert(path, make_row(" "))
    assert not path.exists()


def test_file_without_table_header_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    path.write_text("# Data sources\n\nNo table here.\n", encoding="utf-8")
    before = path.read_bytes()
    with pytest.raises(ValueError):
        upsert(path, make_row())
    assert path.read_bytes() == before
    assert read_rows(path) == []


def test_last_row_without_trailing_newline(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    one, two = make_row("ds one"), make_row("ds two")
    path.write_text(f"{HEADER}\n{SEPARATOR}\n{one.to_line()}", encoding="utf-8")
    assert upsert(path, two) is True
    assert path.read_text(encoding="utf-8") == (
        f"{HEADER}\n{SEPARATOR}\n{one.to_line()}\n{two.to_line()}"
    )
    assert read_rows(path) == [one, two]


def test_read_rows_missing_file_is_empty(tmp_path: Path) -> None:
    assert read_rows(tmp_path / "absent.md") == []


def test_read_rows_keeps_order_after_several_upserts(tmp_path: Path) -> None:
    path = tmp_path / "SOURCES.md"
    rows = [make_row(f"ds {n}") for n in range(4)]
    for row in rows:
        upsert(path, row)
    upsert(path, make_row("ds 1", sha256="cc" * 32))
    got = read_rows(path)
    assert [r.dataset for r in got] == ["ds 0", "ds 1", "ds 2", "ds 3"]
    assert got[1].sha256 == "cc" * 32
