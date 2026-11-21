"""Tests for the exposure mart schema (migrations 1601 and 1701)."""

from collections.abc import Iterator
from datetime import date
from typing import Any

import psycopg
import pytest

from fire_exposure.db import connect, migrate

DAY = date(2026, 1, 15)
DAY2 = date(2026, 1, 16)
DAY3 = date(2026, 1, 17)
DAY4 = date(2026, 1, 18)
POA = "6001"
KEY_COLUMNS = [
    "utc_date",
    "poa_code_2021",
    "radius_m",
    "building_version_id",
    "filter_profile",
]


@pytest.fixture
def conn(db_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    c = connect(db_dsn)
    try:
        migrate(c)
        yield c
    finally:
        c.close()


def add_version(
    conn: psycopg.Connection[Any], extract: date, letter: str, row_count: int = 0
) -> int:
    row = conn.execute(
        "INSERT INTO ref.building_version "
        "(extract_date, source_sha256, filtered_sha256, row_count) "
        "VALUES (%s, %s, %s, %s) RETURNING version_id",
        (extract, letter * 64, "f" * 64, row_count),
    ).fetchone()
    assert row is not None
    return int(row[0])


def add_computed(
    conn: psycopg.Connection[Any], day: date, profile: str, version: int
) -> None:
    conn.execute(
        "INSERT INTO mart.exposure_computed VALUES (%s, %s, %s)",
        (day, profile, version),
    )


def add_daily(
    conn: psycopg.Connection[Any],
    day: date,
    profile: str,
    version: int,
    buildings: int,
    hotspots: int,
    dwellings: float | None = 0.0,
    ratio: float | None = None,
) -> None:
    conn.execute(
        "INSERT INTO mart.exposure_daily "
        "(utc_date, poa_code_2021, radius_m, building_version_id, filter_profile, "
        "buildings_exposed, hotspots, abs_dwellings_exposed, "
        "osm_buildings_per_dwelling) "
        "VALUES (%s, %s, 1000, %s, %s, %s, %s, %s, %s)",
        (day, POA, version, profile, buildings, hotspots, dwellings, ratio),
    )


@pytest.mark.db
def test_static_heat_source_table(conn: psycopg.Connection[Any]) -> None:
    geom = conn.execute(
        "SELECT srid, type FROM geometry_columns "
        "WHERE f_table_schema = 'ref' AND f_table_name = 'static_heat_source'"
    ).fetchone()
    assert geom == (9473, "POLYGON")
    indexes = conn.execute(
        "SELECT indexdef FROM pg_indexes "
        "WHERE schemaname = 'ref' AND tablename = 'static_heat_source'"
    ).fetchall()
    assert any("gist" in row[0] and "geom" in row[0] for row in indexes)
    count = conn.execute("SELECT count(*) FROM ref.static_heat_source").fetchone()
    assert count == (0,)
    columns = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'ref' AND table_name = 'static_heat_source' "
        "ORDER BY ordinal_position"
    ).fetchall()
    assert [c[0] for c in columns] == ["cell_id", "geom", "reason", "built_at"]


@pytest.mark.db
def test_exposure_daily_columns_and_key(conn: psycopg.Connection[Any]) -> None:
    columns = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'mart' AND table_name = 'exposure_daily' "
        "ORDER BY ordinal_position"
    ).fetchall()
    assert [c[0] for c in columns] == [
        *KEY_COLUMNS,
        "buildings_exposed",
        "hotspots",
        "abs_dwellings_exposed",
        "osm_buildings_per_dwelling",
    ]
    key = conn.execute(
        "SELECT a.attname FROM pg_index i "
        "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY (i.indkey) "
        "WHERE i.indrelid = 'mart.exposure_daily'::regclass AND i.indisprimary"
    ).fetchall()
    assert {k[0] for k in key} == set(KEY_COLUMNS)


@pytest.mark.db
def test_exposure_daily_constraints(conn: psycopg.Connection[Any]) -> None:
    version = add_version(conn, date(2026, 11, 1), "a")
    add_computed(conn, DAY, "default", version)
    with pytest.raises(psycopg.errors.CheckViolation):
        add_daily(conn, DAY, "default", version, -1, 1)
    with pytest.raises(psycopg.errors.CheckViolation):
        add_daily(conn, DAY, "default", version, 1, -1)
    add_daily(conn, DAY, "default", version, 1, 1)
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_daily(conn, DAY, "default", version, 2, 2)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        add_daily(conn, DAY2, "default", version, 1, 1)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        add_daily(conn, DAY, "loose", version, 1, 1)


@pytest.mark.db
def test_exposure_current_picks_newest_computed_version(
    conn: psycopg.Connection[Any],
) -> None:
    v1 = add_version(conn, date(2026, 10, 1), "a")
    v2 = add_version(conn, date(2026, 11, 1), "b")
    v3 = add_version(conn, date(2026, 9, 1), "c")
    for day, profile, version in [
        (DAY, "default", v1),
        (DAY, "default", v2),
        (DAY, "loose", v2),
        (DAY2, "default", v1),
        (DAY3, "default", v1),
        (DAY3, "default", v2),
        (DAY4, "default", v1),
        (DAY4, "default", v3),
    ]:
        add_computed(conn, day, profile, version)
    add_daily(conn, DAY, "default", v1, 5, 1)
    add_daily(conn, DAY, "default", v2, 7, 1)
    add_daily(conn, DAY, "loose", v2, 9, 2)
    add_daily(conn, DAY2, "default", v1, 3, 1)
    add_daily(conn, DAY3, "default", v1, 4, 1)
    add_daily(conn, DAY4, "default", v1, 6, 1)
    add_daily(conn, DAY4, "default", v3, 8, 1)
    rows = conn.execute(
        "SELECT * FROM mart.exposure_current ORDER BY utc_date, poa_code_2021, radius_m"
    ).fetchall()
    assert rows == [
        (DAY, POA, 1000, v2, "default", 7, 1, 0.0, None),
        (DAY2, POA, 1000, v1, "default", 3, 1, 0.0, None),
        (DAY4, POA, 1000, v1, "default", 6, 1, 0.0, None),
    ]


@pytest.mark.db
def test_dwelling_columns_constraints(conn: psycopg.Connection[Any]) -> None:
    version = add_version(conn, date(2026, 11, 1), "a")
    add_computed(conn, DAY, "default", version)
    with pytest.raises(psycopg.errors.CheckViolation):
        add_daily(conn, DAY, "default", version, 1, 1, dwellings=-1.0)
    with pytest.raises(psycopg.errors.NotNullViolation):
        add_daily(conn, DAY, "default", version, 1, 1, dwellings=None)
    with pytest.raises(psycopg.errors.CheckViolation):
        add_daily(conn, DAY, "default", version, 1, 1, ratio=-1.0)
    add_daily(conn, DAY, "default", version, 1, 1, dwellings=2.5, ratio=None)
    row = conn.execute(
        "SELECT abs_dwellings_exposed, osm_buildings_per_dwelling "
        "FROM mart.exposure_daily"
    ).fetchone()
    assert row == (2.5, None)


@pytest.mark.db
def test_exposure_current_ends_with_dwelling_columns(
    conn: psycopg.Connection[Any],
) -> None:
    columns = conn.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_schema = 'mart' AND table_name = 'exposure_current' "
        "ORDER BY ordinal_position"
    ).fetchall()
    assert [c[0] for c in columns][-4:] == [
        "buildings_exposed",
        "hotspots",
        "abs_dwellings_exposed",
        "osm_buildings_per_dwelling",
    ]
