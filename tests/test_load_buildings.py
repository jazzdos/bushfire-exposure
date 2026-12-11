"""Tests for the OSM buildings loader, run against the hand-written PBF fixture."""

from __future__ import annotations

import configparser
import datetime
import subprocess
from importlib import resources
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fire_exposure.db import connect, migrate
from fire_exposure.load import buildings as buildings_module
from fire_exposure.load.abs import OgrError, workbook_sha256
from fire_exposure.load.buildings import (
    BuildingLoadError,
    BuildingLoadResult,
    load_buildings,
)
from fire_exposure.sources.firms import load_areas
from fire_exposure.sources.osm import (
    clip_and_filter,
    insert_building_version,
)
from osm_helpers import make_pbf, require_osmium

EXPECTED_IDS = {("r", 201), ("w", 101), ("w", 102), ("n", 301)}
MB_A = (
    "50000100000",
    (
        "POLYGON((115.795 -31.915, 115.815 -31.915, 115.815 -31.895, "
        "115.795 -31.895, 115.795 -31.915))"
    ),
)
MB_B = (
    "50000200000",
    (
        "POLYGON((115.815 -31.925, 115.825 -31.925, 115.825 -31.915, "
        "115.815 -31.915, 115.815 -31.925))"
    ),
)
CHECKSUM_SQL = (
    "SELECT md5(string_agg(osm_type || osm_id || building || ST_AsEWKB(geom)::text"
    " || coalesce(mb_code_2021, '-'), ',' ORDER BY osm_type, osm_id))"
    " FROM ref.building WHERE version_id = %s"
)


def filtered_pbf(tmp_path: Path) -> Path:
    raw = make_pbf(tmp_path)
    filtered = tmp_path / "filtered.osm.pbf"
    clip_and_filter(raw, filtered, bbox=load_areas()["wa"].bbox, work_dir=tmp_path)
    return filtered


def register(
    conn: psycopg.Connection[Any], pbf: Path, extract_date: datetime.date, source: str
) -> int:
    return insert_building_version(
        conn,
        extract_date=extract_date,
        source_sha256=source * 64,
        filtered_sha256=workbook_sha256(pbf),
    )


def add_mesh_blocks(
    conn: psycopg.Connection[Any], blocks: tuple[tuple[str, str], ...] = (MB_A, MB_B)
) -> None:
    for code, wkt in blocks:
        conn.execute(
            "INSERT INTO ref.mesh_block (mb_code_2021, mb_category, state_code,"
            " dwellings, persons, poa_code_2021, geom) VALUES"
            " (%s, 'Residential', '5', 1, 1, '6000',"
            " ST_Multi(ST_Transform(ST_GeomFromText(%s, 4326), 9473)))",
            (code, wkt),
        )


def stage_tables(conn: psycopg.Connection[Any]) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT table_name FROM information_schema.tables"
            " WHERE table_schema = 'stage'"
        ).fetchall()
    ]


def partitions(conn: psycopg.Connection[Any]) -> list[str]:
    return [
        r[0]
        for r in conn.execute(
            "SELECT c.relname FROM pg_inherits i"
            " JOIN pg_class c ON c.oid = i.inhrelid"
            " WHERE i.inhparent = 'ref.building'::regclass ORDER BY c.relname"
        ).fetchall()
    ]


@pytest.fixture
def env(db_dsn: str, tmp_path: Path) -> tuple[psycopg.Connection[Any], Path, int]:
    require_osmium()
    conn = connect(db_dsn)
    migrate(conn)
    pbf = filtered_pbf(tmp_path)
    version = register(conn, pbf, datetime.date(2026, 11, 19), "a")
    return conn, pbf, version


@pytest.mark.db
def test_load_fills_partition_with_every_fixture_building(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    conn, pbf, version = env
    result = load_buildings(db_dsn, pbf=pbf)
    assert result == BuildingLoadResult(
        action="loaded",
        version_id=version,
        row_count=4,
        polygons=3,
        points=1,
        without_mesh_block=4,
    )
    rows = conn.execute(
        f"SELECT osm_type, osm_id, building, ST_GeometryType(geom)"
        f" FROM ref.building_v{version}"
    ).fetchall()
    assert len(rows) == 4
    assert {(r[0], r[1]) for r in rows} == EXPECTED_IDS
    assert [r[3] for r in rows].count("ST_Point") == 1
    point = next(r for r in rows if r[0] == "n")
    assert point[2] == "yes"
    row = conn.execute(
        "SELECT row_count FROM ref.building_version WHERE version_id = %s", (version,)
    ).fetchone()
    assert row == (4,)
    assert stage_tables(conn) == []


@pytest.mark.db
def test_buildings_carry_the_mesh_block_that_contains_them(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    conn, pbf, version = env
    add_mesh_blocks(conn)
    result = load_buildings(db_dsn, pbf=pbf)
    codes = dict(
        ((r[0], r[1]), r[2])
        for r in conn.execute(
            f"SELECT osm_type, osm_id, mb_code_2021 FROM ref.building_v{version}"
        ).fetchall()
    )
    assert codes == {
        ("w", 101): MB_A[0],
        ("w", 102): MB_A[0],
        ("r", 201): MB_B[0],
        ("n", 301): None,
    }
    assert result.without_mesh_block == 1


@pytest.mark.db
def test_second_version_keeps_the_first_and_becomes_current(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int], tmp_path: Path
) -> None:
    conn, pbf, v1 = env
    assert conn.execute("SELECT count(*) FROM ref.building_current").fetchone() == (0,)
    load_buildings(db_dsn, pbf=pbf)
    before = conn.execute(CHECKSUM_SQL, (v1,)).fetchone()
    sha_before = workbook_sha256(pbf)

    pbf2 = tmp_path / "filtered2.osm.pbf"
    subprocess.run(
        [
            require_osmium(),
            "cat",
            str(pbf),
            "-o",
            str(pbf2),
            "--overwrite",
            "--output-header=osmosis_replication_timestamp=2026-12-19T20:21:22Z",
        ],
        check=True,
        capture_output=True,
    )
    assert workbook_sha256(pbf2) != sha_before
    v2 = register(conn, pbf2, datetime.date(2026, 12, 19), "b")
    assert v2 != v1
    load_buildings(db_dsn, pbf=pbf2)

    assert conn.execute(CHECKSUM_SQL, (v1,)).fetchone() == before
    assert workbook_sha256(pbf) == sha_before
    assert partitions(conn) == [f"building_v{v1}", f"building_v{v2}"]
    current = conn.execute(
        "SELECT DISTINCT version_id FROM ref.building_current"
    ).fetchall()
    assert current == [(v2,)]
    assert conn.execute("SELECT count(*) FROM ref.building_current").fetchone() == (4,)


@pytest.mark.db
def test_reloading_the_same_version_changes_nothing(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    conn, pbf, version = env
    first = load_buildings(db_dsn, pbf=pbf)
    checksum = conn.execute(CHECKSUM_SQL, (version,)).fetchone()
    assert checksum is not None and checksum[0] is not None
    second = load_buildings(db_dsn, pbf=pbf, ogr2ogr="no-such-ogr2ogr-binary")
    assert first.action == "loaded"
    assert second.action == "unchanged"
    assert (second.version_id, second.row_count, second.polygons, second.points) == (
        version,
        4,
        3,
        1,
    )
    assert conn.execute(CHECKSUM_SQL, (version,)).fetchone() == checksum


@pytest.mark.db
def test_parent_is_list_partitioned_in_9473_and_partitions_have_gist_indexes(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    conn, pbf, _ = env
    load_buildings(db_dsn, pbf=pbf)
    assert conn.execute("SELECT Find_SRID('ref', 'building', 'geom')").fetchone() == (
        9473,
    )
    strat = conn.execute(
        "SELECT partstrat FROM pg_partitioned_table"
        " WHERE partrelid = 'ref.building'::regclass"
    ).fetchone()
    assert strat == ("l",)
    names = partitions(conn)
    assert names
    for name in names:
        gist = conn.execute(
            "SELECT count(*) FROM pg_index x"
            " JOIN pg_class t ON t.oid = x.indrelid"
            " JOIN pg_class i ON i.oid = x.indexrelid"
            " JOIN pg_am am ON am.oid = i.relam"
            " WHERE t.relname = %s AND am.amname = 'gist'",
            (name,),
        ).fetchone()
        assert gist == (1,)


@pytest.mark.db
def test_failed_loads_leave_no_partition_and_no_row_count(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int], tmp_path: Path
) -> None:
    conn, pbf, version = env
    other = tmp_path / "other.osm.pbf"
    other.write_bytes(b"not registered")
    with pytest.raises(BuildingLoadError, match="ref fetch-osm"):
        load_buildings(db_dsn, pbf=other)
    with pytest.raises(BuildingLoadError):
        load_buildings(db_dsn, pbf=tmp_path / "missing.osm.pbf")
    assert partitions(conn) == []

    with pytest.raises(OgrError):
        load_buildings(db_dsn, pbf=pbf, ogr2ogr="no-such-ogr2ogr-binary")
    assert partitions(conn) == []
    assert stage_tables(conn) == []
    row = conn.execute(
        "SELECT row_count FROM ref.building_version WHERE version_id = %s", (version,)
    ).fetchone()
    assert row == (None,)


@pytest.mark.db
def test_failure_inside_the_partition_transaction_rolls_everything_back(
    db_dsn: str,
    env: tuple[psycopg.Connection[Any], Path, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conn, pbf, version = env
    real_insert = buildings_module._insert_buildings

    def insert_then_fail(c: psycopg.Connection[Any], version_id: int) -> None:
        real_insert(c, version_id)
        raise RuntimeError("simulated failure after the insert")

    monkeypatch.setattr(buildings_module, "_insert_buildings", insert_then_fail)
    with pytest.raises(RuntimeError, match="simulated failure"):
        load_buildings(db_dsn, pbf=pbf)
    assert partitions(conn) == []
    assert stage_tables(conn) == []
    row = conn.execute(
        "SELECT row_count FROM ref.building_version WHERE version_id = %s", (version,)
    ).fetchone()
    assert row == (None,)

    monkeypatch.undo()
    assert load_buildings(db_dsn, pbf=pbf).action == "loaded"


# Two mesh blocks that share the vertex (116.1, -32.0); the higher code is added
# first so insertion order cannot explain the tie-break.
MB_HIGH = (
    "50000900000",
    ("POLYGON((116.0 -32.1, 116.1 -32.1, 116.1 -32.0, 116.0 -32.0, 116.0 -32.1))"),
)
MB_LOW = (
    "50000400000",
    ("POLYGON((116.1 -32.1, 116.2 -32.1, 116.2 -32.0, 116.1 -32.0, 116.1 -32.1))"),
)
SQUARE = (
    "MULTIPOLYGON(((116.02 -32.08, 116.03 -32.08, 116.03 -32.07, "
    "116.02 -32.07, 116.02 -32.08)))"
)


@pytest.mark.db
def test_loader_skips_non_buildings_and_takes_the_lowest_code_on_a_shared_boundary(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    conn, _, version = env
    add_mesh_blocks(conn, (MB_HIGH, MB_LOW))
    conn.execute("CREATE SCHEMA IF NOT EXISTS stage")
    conn.execute(
        "CREATE TABLE stage.osm_building_pt"
        " (osm_id text, building text, geom geometry(Point, 4326))"
    )
    conn.execute(
        "CREATE TABLE stage.osm_building_mp (osm_id text, osm_way_id text,"
        " building text, geom geometry(MultiPolygon, 4326))"
    )
    for osm_id, building, wkt in (
        ("1", "yes", "POINT(116.1 -32.0)"),
        ("2", None, "POINT(116.05 -32.05)"),
        ("3", "no", "POINT(116.05 -32.05)"),
    ):
        conn.execute(
            "INSERT INTO stage.osm_building_pt"
            " VALUES (%s, %s, ST_GeomFromText(%s, 4326))",
            (osm_id, building, wkt),
        )
    for way_id, building in ((10, "house"), (11, "no"), (12, None)):
        conn.execute(
            "INSERT INTO stage.osm_building_mp VALUES"
            " (NULL, %s, %s, ST_GeomFromText(%s, 4326))",
            (str(way_id), building, SQUARE),
        )
    try:
        buildings_module._replace_partition(conn, version)
        rows = conn.execute(
            f"SELECT osm_type, osm_id, mb_code_2021 FROM ref.building_v{version}"
            " ORDER BY osm_type, osm_id"
        ).fetchall()
    finally:
        conn.execute(
            "DROP TABLE IF EXISTS stage.osm_building_pt, stage.osm_building_mp"
        )
    assert rows == [("n", 1, MB_LOW[0]), ("w", 10, MB_HIGH[0])]


def test_osmconf_adds_building_to_points_and_keeps_it_on_multipolygons() -> None:
    text = (resources.files("fire_exposure.load") / "osmconf.ini").read_text()
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.read_string(text)
    assert "building" in parser["points"]["attributes"].split(",")
    assert "building" in parser["multipolygons"]["attributes"].split(",")


def building_versions(conn: psycopg.Connection[Any]) -> list[tuple[Any, ...]]:
    return conn.execute(
        "SELECT version_id, extract_date, source_sha256, filtered_sha256, row_count"
        " FROM ref.building_version ORDER BY version_id"
    ).fetchall()


@pytest.fixture
def unregistered(db_dsn: str, tmp_path: Path) -> tuple[psycopg.Connection[Any], Path]:
    require_osmium()
    conn = connect(db_dsn)
    migrate(conn)
    return conn, filtered_pbf(tmp_path)


@pytest.mark.db
def test_explicit_id_registers_an_unregistered_file_and_loads_it(
    db_dsn: str, unregistered: tuple[psycopg.Connection[Any], Path], tmp_path: Path
) -> None:
    conn, pbf = unregistered
    result = load_buildings(
        db_dsn, pbf=pbf, version_id=3, extract_date=datetime.date(2026, 11, 19)
    )
    assert result == BuildingLoadResult(
        action="loaded",
        version_id=3,
        row_count=4,
        polygons=3,
        points=1,
        without_mesh_block=4,
        registered=True,
    )
    assert partitions(conn) == ["building_v3"]
    assert building_versions(conn) == [
        (3, datetime.date(2026, 11, 19), "0" * 64, workbook_sha256(pbf), 4)
    ]
    assert buildings_module.UNKNOWN_SOURCE_SHA256 == "0" * 64

    # The identity sequence moved past the explicit id.
    other = tmp_path / "other.osm.pbf"
    subprocess.run(
        [
            require_osmium(),
            "cat",
            str(pbf),
            "-o",
            str(other),
            "--overwrite",
            "--output-header=osmosis_replication_timestamp=2026-12-19T20:21:22Z",
        ],
        check=True,
        capture_output=True,
    )
    assert register(conn, other, datetime.date(2026, 12, 19), "b") == 4

    again = load_buildings(
        db_dsn,
        pbf=pbf,
        version_id=3,
        extract_date=datetime.date(2026, 11, 19),
        ogr2ogr="no-such-ogr2ogr-binary",
    )
    assert again.action == "unchanged"
    assert again.version_id == 3
    assert again.registered is False


@pytest.mark.db
def test_default_call_does_not_report_registration(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    _, pbf, version = env
    result = load_buildings(db_dsn, pbf=pbf)
    assert result.version_id == version
    assert result.registered is False


@pytest.mark.db
def test_explicit_id_matching_the_registered_id_loads_as_before(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    _, pbf, version = env
    result = load_buildings(db_dsn, pbf=pbf, version_id=version)
    assert (result.action, result.version_id, result.registered) == (
        "loaded",
        version,
        False,
    )


@pytest.mark.db
def test_explicit_id_that_differs_from_the_registered_id_changes_nothing(
    db_dsn: str, env: tuple[psycopg.Connection[Any], Path, int]
) -> None:
    conn, pbf, version = env
    assert version == 1
    before = building_versions(conn)
    with pytest.raises(BuildingLoadError, match=r"version 1.*2|2.*version 1"):
        load_buildings(
            db_dsn, pbf=pbf, version_id=2, extract_date=datetime.date(2026, 11, 19)
        )
    assert building_versions(conn) == before
    assert partitions(conn) == []
    assert stage_tables(conn) == []


@pytest.mark.db
def test_explicit_id_without_extract_date_registers_nothing(
    db_dsn: str, unregistered: tuple[psycopg.Connection[Any], Path]
) -> None:
    conn, pbf = unregistered
    with pytest.raises(BuildingLoadError, match="--extract-date"):
        load_buildings(db_dsn, pbf=pbf, version_id=3)
    assert building_versions(conn) == []
    assert partitions(conn) == []


@pytest.mark.db
def test_explicit_id_used_by_another_file_changes_nothing(
    db_dsn: str, unregistered: tuple[psycopg.Connection[Any], Path], tmp_path: Path
) -> None:
    conn, pbf = unregistered
    other = tmp_path / "other.osm.pbf"
    other.write_bytes(b"a different file")
    taken = register(conn, other, datetime.date(2026, 10, 1), "c")
    before = building_versions(conn)
    with pytest.raises(BuildingLoadError, match=rf"version {taken}.*exists"):
        load_buildings(
            db_dsn,
            pbf=pbf,
            version_id=taken,
            extract_date=datetime.date(2026, 11, 19),
        )
    assert building_versions(conn) == before
    assert partitions(conn) == []


@pytest.mark.db
def test_failed_explicit_load_keeps_the_row_and_a_rerun_loads_it(
    db_dsn: str, unregistered: tuple[psycopg.Connection[Any], Path]
) -> None:
    conn, pbf = unregistered
    extract = datetime.date(2026, 11, 19)
    with pytest.raises(OgrError):
        load_buildings(
            db_dsn,
            pbf=pbf,
            version_id=3,
            extract_date=extract,
            ogr2ogr="no-such-ogr2ogr-binary",
        )
    assert [(r[0], r[4]) for r in building_versions(conn)] == [(3, None)]
    assert partitions(conn) == []
    result = load_buildings(db_dsn, pbf=pbf, version_id=3, extract_date=extract)
    assert (result.action, result.version_id, result.registered) == (
        "loaded",
        3,
        False,
    )
    assert partitions(conn) == ["building_v3"]
