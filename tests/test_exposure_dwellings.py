"""Tests for the ABS dwellings check in the exposure transform (migration 1701)."""

import math
from datetime import date
from typing import Any

import psycopg
import pytest

import exposure_helpers as eh
from fire_exposure.exposure import compute_exposure

X0, Y0 = eh.X0, eh.Y0
TOL = 1e-6
FAR_MB = "50000000099"

_DISC = "ST_Buffer(ST_SetSRID(ST_MakePoint(%s, %s), 9473), 1000)"
_SHARES_SQL = (
    "WITH u AS (SELECT ST_UnaryUnion(ST_Collect(ST_Buffer(h.geom, %s::integer))) "
    "AS geom FROM core.hotspot h) "
    "SELECT m.mb_code_2021, m.dwellings * CASE WHEN ST_Covers(u.geom, m.geom) "
    "THEN 1.0 "
    "ELSE ST_Area(ST_Intersection(m.geom, u.geom)) / ST_Area(m.geom) END "
    "FROM u JOIN ref.mesh_block m ON ST_Intersects(m.geom, u.geom) "
    "ORDER BY m.mb_code_2021"
)


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def _loaded_version(conn: psycopg.Connection[Any]) -> int:
    """A loaded building version holding one building far from every hotspot."""
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 99, eh.point(X0 + 500_000, Y0), None)
    eh.mark_loaded(conn, v)
    return v


def _compute(conn: psycopg.Connection[Any]) -> None:
    compute_exposure(conn, eh.start_run(conn), eh.DAY)


def _dwellings_by_radius(
    conn: psycopg.Connection[Any], poa: str
) -> dict[int, tuple[float, float | None]]:
    return {r[1]: (r[4], r[5]) for r in eh.abs_rows(conn) if r[0] == poa}


@pytest.mark.db
def test_half_the_block_inside_the_buffer(conn: psycopg.Connection[Any]) -> None:
    _loaded_version(conn)
    eh.add_mesh_block_sql(
        conn,
        "50000000001",
        "6001",
        10,
        f"ST_Multi(ST_Union({_DISC}, ST_Translate({_DISC}, 2500, 0)))",
        (X0, Y0, X0, Y0),
    )
    eh.add_hotspot(conn, "H1", X0, Y0)
    _compute(conn)
    got = _dwellings_by_radius(conn, "6001")
    assert sorted(got) == [1000, 5000, 10000]
    assert got[1000][0] == pytest.approx(5.0, abs=TOL)
    assert got[5000][0] == pytest.approx(10.0, abs=TOL)
    assert got[10000][0] == pytest.approx(10.0, abs=TOL)


@pytest.mark.db
def test_overlapping_buffers_count_a_block_once(
    conn: psycopg.Connection[Any],
) -> None:
    _loaded_version(conn)
    eh.add_mesh_block(
        conn, "50000000001", "6001", dwellings=8, geom=eh.square(X0, Y0, 100)
    )
    eh.add_hotspot(conn, "H1", X0 - 100, Y0)
    eh.add_hotspot(conn, "H2", X0 + 100, Y0)
    _compute(conn)
    got = _dwellings_by_radius(conn, "6001")
    assert sorted(got) == [1000, 5000, 10000]
    for radius in eh.RADII:
        assert got[radius][0] == pytest.approx(8.0, abs=TOL)


def _seed_partial_overlap(conn: psycopg.Connection[Any]) -> None:
    _loaded_version(conn)
    eh.add_mesh_block(
        conn, "50000000001", "6001", dwellings=7, geom=eh.square(X0 + 700, Y0, 3000)
    )
    eh.add_hotspot(conn, "H1", X0, Y0)
    eh.add_hotspot(conn, "H2", X0 + 1500, Y0)


@pytest.mark.db
def test_partial_overlap_matches_postgis_union_share(
    conn: psycopg.Connection[Any],
) -> None:
    _seed_partial_overlap(conn)
    _compute(conn)
    got = _dwellings_by_radius(conn, "6001")
    for radius in eh.RADII:
        row = conn.execute(
            "SELECT ST_Area(ST_Intersection(m.geom, ST_Union("
            "ST_Buffer(ST_SetSRID(ST_MakePoint(%s, %s), 9473), %s), "
            "ST_Buffer(ST_SetSRID(ST_MakePoint(%s, %s), 9473), %s)))) "
            "/ ST_Area(m.geom) * m.dwellings "
            "FROM ref.mesh_block m WHERE m.mb_code_2021 = '50000000001'",
            (X0, Y0, radius, X0 + 1500, Y0, radius),
        ).fetchone()
        assert row is not None
        assert 0 < row[0] <= 7.0 + TOL
        assert got[radius][0] == pytest.approx(row[0], abs=TOL)
    assert 0 < got[1000][0] < 7.0


@pytest.mark.db
def test_ratio_is_null_without_mapped_dwellings(
    conn: psycopg.Connection[Any],
) -> None:
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(X0 + 500, Y0), "50000000001")
    eh.mark_loaded(conn, v)
    eh.add_mesh_block(conn, "50000000001", "6001", dwellings=5)
    eh.add_hotspot(conn, "H1", X0, Y0)
    _compute(conn)
    rows = eh.abs_rows(conn)
    assert [(r[0], r[1], r[2], r[4], r[5]) for r in rows] == [
        ("6001", r, 1, 0.0, None) for r in eh.RADII
    ]


@pytest.mark.db
def test_ratio_is_buildings_over_dwellings(conn: psycopg.Connection[Any]) -> None:
    v = eh.add_building_version(conn, date(2026, 11, 1))
    for i in range(4):
        eh.add_building(conn, v, i + 1, eh.point(X0 + 100 * i, Y0 + 50), "50000000001")
    eh.mark_loaded(conn, v)
    eh.add_mesh_block(
        conn, "50000000001", "6001", dwellings=2, geom=eh.square(X0, Y0, 100)
    )
    eh.add_hotspot(conn, "H1", X0, Y0)
    _compute(conn)
    rows = eh.abs_rows(conn)
    assert len(rows) == 3
    for poa, _radius, buildings, hotspots, dwellings, ratio in rows:
        assert (poa, buildings, hotspots) == ("6001", 4, 1)
        assert dwellings == pytest.approx(2.0, abs=TOL)
        assert ratio == pytest.approx(2.0, abs=TOL)


@pytest.mark.db
def test_dwelling_only_postal_area_gets_a_row(conn: psycopg.Connection[Any]) -> None:
    _loaded_version(conn)
    eh.add_mesh_block(
        conn, "50000000005", "6005", dwellings=6, geom=eh.square(X0, Y0, 100)
    )
    eh.add_hotspot(conn, "H1", X0, Y0)
    _compute(conn)
    rows = eh.abs_rows(conn)
    assert [(r[0], r[1], r[2], r[3], r[5]) for r in rows] == [
        ("6005", r, 0, 0, 0.0) for r in eh.RADII
    ]
    assert all(r[4] > 0 for r in rows)
    assert all(r[4] == pytest.approx(6.0, abs=TOL) for r in rows)


@pytest.mark.db
def test_no_row_when_nothing_is_exposed(conn: psycopg.Connection[Any]) -> None:
    _loaded_version(conn)
    eh.add_mesh_block(
        conn, "50000000010", "6010", dwellings=10, geom=eh.square(X0 + 100_000, Y0, 100)
    )
    eh.add_mesh_block(
        conn, "50000000011", "6011", dwellings=0, geom=eh.square(X0, Y0, 100)
    )
    eh.add_mesh_block(conn, "50000000012", "6012", dwellings=50)
    eh.add_hotspot(conn, "H1", X0, Y0)
    _compute(conn)
    assert eh.abs_rows(conn) == []


@pytest.mark.db
def test_rerun_is_byte_identical_with_fractional_shares(
    conn: psycopg.Connection[Any],
) -> None:
    _seed_partial_overlap(conn)
    eh.add_mesh_block(
        conn,
        "50000000002",
        "6001",
        dwellings=3,
        geom=eh.square(X0 - 300, Y0 + 400, 1700),
    )
    _compute(conn)
    first = eh.mart_checksum(conn)
    assert any(r[4] != round(r[4]) for r in eh.abs_rows(conn))
    _compute(conn)
    assert eh.mart_checksum(conn) == first


@pytest.mark.db
def test_dwellings_sum_follows_mesh_block_code_order(
    conn: psycopg.Connection[Any],
) -> None:
    """abs_dwellings_exposed adds the mesh blocks' shares in mb_code_2021 order.

    Float addition is not associative, so another order can change the last bit
    and the history content hash.
    """
    _loaded_version(conn)
    codes = [f"500000{k:05d}" for k in range(1, 13)]
    for k in reversed(range(12)):
        angle = 2 * math.pi * k / 12
        eh.add_mesh_block(
            conn,
            codes[k],
            "6001",
            dwellings=3 + k,
            geom=eh.square(
                X0 + 1000 * math.cos(angle), Y0 + 1000 * math.sin(angle), 300 + 17 * k
            ),
        )
    eh.add_hotspot(conn, "H1", X0, Y0)
    shares = [row[1] for row in conn.execute(_SHARES_SQL, (1000,)).fetchall()]
    assert len(shares) == 12
    # Explicit loops: Python 3.12's sum() compensates float addition.
    in_code_order = 0.0
    for s in shares:
        in_code_order += s
    reversed_order = 0.0
    for s in reversed(shares):
        reversed_order += s
    # Precondition: the two orders differ in the last bit.
    assert in_code_order != reversed_order
    _compute(conn)
    assert _dwellings_by_radius(conn, "6001")[1000][0] == in_code_order
