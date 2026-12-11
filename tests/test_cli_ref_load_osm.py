"""Tests for the `ref load-osm` command, run against the hand-written PBF fixture."""

import datetime
import shutil
from pathlib import Path

import psycopg
import pytest
from typer.testing import CliRunner

from fire_exposure.cli import build_app
from fire_exposure.config import DATA_ROOT_ENV
from fire_exposure.db import connect, migrate
from fire_exposure.load.abs import workbook_sha256
from fire_exposure.sources.firms import load_areas
from fire_exposure.sources.osm import clip_and_filter, insert_building_version
from osm_helpers import make_pbf

LOADED_LINES = [
    "loaded building version 1",
    "buildings: 4 (3 polygons, 1 points)",
    "without mesh block: 4",
]
LANDED_NAME = "australia-261119.wa-buildings.osm.pbf"


def filtered_pbf(tmp_path: Path) -> Path:
    raw = make_pbf(tmp_path)
    filtered = tmp_path / "filtered.osm.pbf"
    clip_and_filter(raw, filtered, bbox=load_areas()["wa"].bbox, work_dir=tmp_path)
    return filtered


def prepared(db_dsn: str) -> psycopg.Connection[tuple[object, ...]]:
    conn = connect(db_dsn)
    migrate(conn)
    return conn


def register(conn: psycopg.Connection[tuple[object, ...]], pbf: Path) -> int:
    return insert_building_version(
        conn,
        extract_date=datetime.date(2026, 11, 19),
        source_sha256="a" * 64,
        filtered_sha256=workbook_sha256(pbf),
    )


def land(data_root: Path, source: Path, stamp: str, name: str = LANDED_NAME) -> Path:
    target = data_root / "raw" / "osm_buildings" / stamp / name
    target.parent.mkdir(parents=True)
    shutil.copyfile(source, target)
    return target


def test_ref_help_lists_load_osm() -> None:
    result = CliRunner().invoke(build_app(), ["ref", "--help"])
    assert result.exit_code == 0
    assert "load-osm" in result.output


@pytest.mark.db
def test_load_osm_reports_counts_then_unchanged(db_dsn: str, tmp_path: Path) -> None:
    conn = prepared(db_dsn)
    pbf = filtered_pbf(tmp_path)
    register(conn, pbf)
    runner = CliRunner()
    args = ["ref", "load-osm", "--pbf", str(pbf), "--dsn", db_dsn]
    first = runner.invoke(build_app(), args)
    assert first.exit_code == 0, first.output
    assert first.output.splitlines() == LOADED_LINES
    assert db_dsn not in first.output
    again = runner.invoke(build_app(), args)
    assert again.exit_code == 0, again.output
    assert again.output.splitlines() == [
        "unchanged building version 1",
        *LOADED_LINES[1:],
    ]


@pytest.mark.db
def test_default_pbf_is_the_last_file_in_the_newest_directory(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = prepared(db_dsn)
    pbf = filtered_pbf(tmp_path)
    register(conn, pbf)
    data_root = tmp_path / "data"
    # An older fetch and an earlier file in the newest directory are not used.
    older = land(data_root, pbf, "20250101T000000Z")
    older.write_bytes(b"not a real file")
    newest = land(data_root, pbf, "20261119T202122Z")
    (newest.parent / "australia-261119.aa-buildings.osm.pbf").write_bytes(b"junk")
    monkeypatch.setenv(DATA_ROOT_ENV, str(data_root))
    result = CliRunner().invoke(build_app(), ["ref", "load-osm", "--dsn", db_dsn])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == LOADED_LINES


@pytest.mark.db
def test_dsn_comes_from_the_environment(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conn = prepared(db_dsn)
    pbf = filtered_pbf(tmp_path)
    register(conn, pbf)
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", db_dsn)
    result = CliRunner().invoke(build_app(), ["ref", "load-osm", "--pbf", str(pbf)])
    assert result.exit_code == 0, result.output


@pytest.mark.parametrize("layout", ["no-root", "empty-root", "empty-stamp"])
def test_no_landed_file_exits_1_pointing_at_fetch(
    layout: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_root = tmp_path / "data"
    if layout != "no-root":
        (data_root / "raw" / "osm_buildings").mkdir(parents=True)
    if layout == "empty-stamp":
        (data_root / "raw" / "osm_buildings" / "20261119T202122Z").mkdir()
    monkeypatch.setenv(DATA_ROOT_ENV, str(data_root))
    result = CliRunner().invoke(
        build_app(), ["ref", "load-osm", "--dsn", "postgresql://u@127.0.0.1:1/none"]
    )
    assert result.exit_code == 1
    assert "ref fetch-osm" in result.output


def test_missing_dsn_exits_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(
        build_app(), ["ref", "load-osm", "--pbf", str(tmp_path)]
    )
    assert result.exit_code == 2
    assert (
        "a database DSN is required: pass --dsn or set FIRE_EXPOSURE_DSN"
        in result.output
    )


def test_missing_pbf_exits_1(tmp_path: Path) -> None:
    missing = tmp_path / "nope.osm.pbf"
    result = CliRunner().invoke(
        build_app(),
        ["ref", "load-osm", "--pbf", str(missing), "--dsn", "postgresql://u@h/d"],
    )
    assert result.exit_code == 1
    assert f"file not found: {missing}" in result.output


@pytest.mark.db
def test_unregistered_pbf_exits_1_and_creates_no_partition(
    db_dsn: str, tmp_path: Path
) -> None:
    conn = prepared(db_dsn)
    pbf = filtered_pbf(tmp_path)
    result = CliRunner().invoke(
        build_app(), ["ref", "load-osm", "--pbf", str(pbf), "--dsn", db_dsn]
    )
    assert result.exit_code == 1
    assert "is not registered in ref.building_version" in result.output
    assert db_dsn not in result.output
    partitions = conn.execute(
        "SELECT count(*) FROM pg_inherits WHERE inhparent = 'ref.building'::regclass"
    ).fetchone()
    assert partitions == (0,)


@pytest.mark.db
def test_explicit_id_registers_and_loads_an_unregistered_file(
    db_dsn: str, tmp_path: Path
) -> None:
    prepared(db_dsn)
    pbf = filtered_pbf(tmp_path)
    args = [
        "ref",
        "load-osm",
        "--pbf",
        str(pbf),
        "--version-id",
        "3",
        "--extract-date",
        "2026-11-19",
        "--dsn",
        db_dsn,
    ]
    first = CliRunner().invoke(build_app(), args)
    assert first.exit_code == 0, first.output
    assert first.output.splitlines() == [
        "registered building version 3 (source digest unknown)",
        "loaded building version 3",
        *LOADED_LINES[1:],
    ]
    again = CliRunner().invoke(build_app(), args)
    assert again.exit_code == 0, again.output
    assert again.output.splitlines() == [
        "unchanged building version 3",
        *LOADED_LINES[1:],
    ]


@pytest.mark.db
def test_explicit_id_without_extract_date_exits_1(db_dsn: str, tmp_path: Path) -> None:
    prepared(db_dsn)
    pbf = filtered_pbf(tmp_path)
    result = CliRunner().invoke(
        build_app(),
        ["ref", "load-osm", "--pbf", str(pbf), "--version-id", "3", "--dsn", db_dsn],
    )
    assert result.exit_code == 1
    assert "--extract-date" in result.output


def test_extract_date_without_version_id_exits_2(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        build_app(),
        [
            "ref",
            "load-osm",
            "--pbf",
            str(tmp_path),
            "--extract-date",
            "2026-11-19",
            "--dsn",
            "postgresql://u@h/d",
        ],
    )
    assert result.exit_code == 2
    assert "--extract-date requires --version-id" in result.output


def test_unparseable_extract_date_exits_2(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        build_app(),
        [
            "ref",
            "load-osm",
            "--pbf",
            str(tmp_path),
            "--version-id",
            "3",
            "--extract-date",
            "19/11/2026",
            "--dsn",
            "postgresql://u@h/d",
        ],
    )
    assert result.exit_code == 2
    assert "--extract-date" in result.output
