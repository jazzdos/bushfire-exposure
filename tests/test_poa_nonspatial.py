"""Characterise a Postal Area code with no ref.postal_area row.

A mesh block can carry a poa_code_2021 (here 9797) that has no row in
ref.postal_area, so no polygon. These tests record what the pipeline does
with it: exposure is computed and stored under that code, the CSV files carry
its rows, the exposure GeoJSON carries them as features with null geometry,
and the Postal Area polygon layer omits it.
"""

import json
from typing import Any

import pytest

import exposure_helpers as eh
from fire_exposure.exposure import compute_exposure
from fire_exposure.publish import build_files
from test_publish import add_postal_areas, csv_properties, parse_csv

CODE = "9797"
RADII = (1000, 5000, 10000)


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def seed_nonspatial(conn: Any) -> None:
    """The hand fixture plus one mesh block whose code has no Postal Area row."""
    add_postal_areas(conn)
    fixture = eh.seed_hand_fixture(conn)
    eh.add_mesh_block(
        conn,
        "50000000009",
        CODE,
        dwellings=4,
        geom=eh.square(eh.X0, eh.Y0 + 500, 400),
    )
    eh.add_building(
        conn,
        fixture.version_id,
        7,
        eh.point(eh.X0, eh.Y0 + 500),
        "50000000009",
    )
    eh.mark_loaded(conn, fixture.version_id)
    compute_exposure(
        conn,
        eh.start_run(conn),
        eh.DAY,
        building_version_id=fixture.version_id,
    )


def csv_rows_for(data: bytes) -> list[list[str]]:
    return [row for row in parse_csv(data)[1:] if row[1] == CODE]


@pytest.mark.db
def test_code_without_polygon_is_computed(conn: Any) -> None:
    seed_nonspatial(conn)

    assert (
        conn.execute(
            "SELECT count(*) FROM ref.postal_area WHERE poa_code_2021 = %s", (CODE,)
        ).fetchone()[0]
        == 0
    )
    assert (
        conn.execute(
            "SELECT count(*) FROM ref.mesh_block WHERE poa_code_2021 = %s", (CODE,)
        ).fetchone()[0]
        == 1
    )

    abs_rows = eh.abs_rows(conn)
    assert [r for r in abs_rows if r[0] == CODE] == [
        (CODE, radius, 1, 1, 4.0, 0.25) for radius in RADII
    ]
    assert {r[0] for r in abs_rows} == {"6001", "6002", "6003", CODE}

    others = [r for r in eh.mart_rows(conn) if r[0] != CODE]
    assert others == [
        ("6001", 1000, 1, 1),
        ("6001", 5000, 2, 1),
        ("6001", 10000, 3, 2),
        ("6002", 1000, 1, 1),
        ("6002", 5000, 1, 1),
        ("6002", 10000, 1, 1),
        ("6003", 5000, 1, 1),
        ("6003", 10000, 1, 1),
    ]

    current = conn.execute(
        "SELECT radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, "
        "osm_buildings_per_dwelling FROM mart.exposure_current "
        "WHERE poa_code_2021 = %s ORDER BY radius_m",
        (CODE,),
    ).fetchall()
    assert current == [(radius, 1, 1, 4.0, 0.25) for radius in RADII]


@pytest.mark.db
def test_code_without_polygon_is_in_csv_files(conn: Any) -> None:
    seed_nonspatial(conn)
    files = build_files(conn)

    for path in ("data/exposure_latest.csv", "data/history/2026-01-15.csv"):
        rows = csv_rows_for(files[path])
        assert len(rows) == 3
        for row, radius in zip(rows, RADII, strict=True):
            assert row[0] == "2026-01-15"
            assert int(row[2]) == radius
            assert int(row[3]) == 1
            assert int(row[4]) == 1
            assert float(row[5]) == 4.0
            assert float(row[6]) == 0.25

    current = conn.execute(
        "SELECT radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, "
        "osm_buildings_per_dwelling FROM mart.exposure_current "
        "WHERE poa_code_2021 = %s ORDER BY radius_m",
        (CODE,),
    ).fetchall()
    latest = csv_rows_for(files["data/exposure_latest.csv"])
    assert [
        (int(r[2]), int(r[3]), int(r[4]), float(r[5]), float(r[6])) for r in latest
    ] == [(r[0], r[1], r[2], float(r[3]), float(r[4])) for r in current]


@pytest.mark.db
def test_code_without_polygon_has_null_geometry_features(conn: Any) -> None:
    seed_nonspatial(conn)
    files = build_files(conn)

    latest = csv_rows_for(files["data/exposure_latest.csv"])
    features = json.loads(files["data/exposure_latest.geojson"])["features"]
    nonspatial = [f for f in features if f["properties"]["poa_code_2021"] == CODE]
    assert len(nonspatial) == 3
    for feature, row in zip(nonspatial, latest, strict=True):
        assert feature["geometry"] is None
        assert feature["properties"] == csv_properties(row)
    assert all(
        f["geometry"] is not None
        for f in features
        if f["properties"]["poa_code_2021"] != CODE
    )

    areas = json.loads(files["data/postal_areas.geojson"])["features"]
    assert {f["properties"]["poa_code_2021"] for f in areas} == {
        "6001",
        "6002",
        "6003",
    }
