"""Tests for compute_exposure and its transform SQL."""

import math
import re
import subprocess
import threading
import uuid
import zipfile
from datetime import date, datetime
from pathlib import Path
from typing import Any

import psycopg
import pytest

import exposure_helpers as eh
from fire_exposure import runlog
from fire_exposure.db import connect
from fire_exposure.exposure import (
    TRANSFORM_PATH,
    ExposureConfig,
    ExposureError,
    FilterProfile,
    compute_exposure,
    load_config,
)
from fire_exposure.load.hotspots import date_lock_key

DAY = eh.DAY
DAY2 = date(2026, 1, 16)
X0, Y0 = eh.X0, eh.Y0

HAND_EXPECTED = [
    ("6001", 1000, 1, 1),
    ("6001", 5000, 2, 1),
    ("6001", 10000, 3, 2),
    ("6002", 1000, 1, 1),
    ("6002", 5000, 1, 1),
    ("6002", 10000, 1, 1),
    ("6003", 5000, 1, 1),
    ("6003", 10000, 1, 1),
]
AFTER_DELETING_H2 = [
    ("6001", 1000, 1, 1),
    ("6001", 5000, 2, 1),
    ("6001", 10000, 2, 1),
    ("6003", 5000, 1, 1),
    ("6003", 10000, 1, 1),
]
ALL_RADII_ONE_ONE = [("6001", r, 1, 1) for r in eh.RADII]
NO_UNASSIGNED = {"1000": 0, "5000": 0, "10000": 0}


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def _simple_version(
    conn: psycopg.Connection[Any], extract: date, *, loaded: bool = True
) -> int:
    v = eh.add_building_version(conn, extract)
    eh.add_building(conn, v, 1, eh.point(X0 + 500, Y0), eh.MB_6001)
    if loaded:
        eh.mark_loaded(conn, v)
    return v


@pytest.mark.db
def test_hand_fixture_counts(conn: psycopg.Connection[Any]) -> None:
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    result = compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == HAND_EXPECTED
    assert result.rows_written == 8
    assert result.building_version_id == fixture.version_id
    assert result.unassigned_buildings_exposed == NO_UNASSIGNED
    expected = {"unassigned_buildings_exposed": NO_UNASSIGNED}
    assert eh.stored_counts(conn, run.run_id) == expected
    assert run.counts == expected


@pytest.mark.db
def test_unassigned_building_goes_to_run_counts_not_mart(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(X0 + 300, Y0), None)
    eh.add_building(conn, v, 2, eh.point(X0 + 2000, Y0), eh.MB_6001)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "H", X0, Y0)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == [("6001", 5000, 1, 1), ("6001", 10000, 1, 1)]
    stored = eh.stored_counts(conn, run.run_id)
    assert stored["unassigned_buildings_exposed"] == {
        "1000": 1,
        "5000": 1,
        "10000": 1,
    }
    computed = conn.execute(
        "SELECT count(*) FROM mart.exposure_computed WHERE utc_date = %s", (DAY,)
    ).fetchone()
    assert computed == (1,)


@pytest.mark.db
def test_mb_code_missing_from_mesh_block_counts_as_unassigned(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(X0 + 300, Y0), "59999999999")
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "H", X0, Y0)
    run = eh.start_run(conn)
    result = compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == []
    assert result.rows_written == 0
    assert result.unassigned_buildings_exposed == {"1000": 1, "5000": 1, "10000": 1}


@pytest.mark.db
def test_current_view_through_compute(conn: psycopg.Connection[Any]) -> None:
    eh.add_standard_mesh_blocks(conn)
    v1 = eh.add_building_version(conn, date(2026, 10, 1))
    eh.add_building(conn, v1, 1, eh.point(X0 + 500, Y0), eh.MB_6001)
    v2 = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v2, 1, eh.point(X0 + 500, Y0), eh.MB_6001)
    eh.add_building(conn, v2, 2, eh.point(X0 + 800, Y0), eh.MB_6001)
    eh.mark_loaded(conn, v1)
    eh.mark_loaded(conn, v2)
    eh.add_hotspot(conn, "H-day", X0, Y0)
    eh.add_hotspot(conn, "H-day2", X0, Y0, day=DAY2)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, building_version_id=v1)
    compute_exposure(conn, run, DAY, building_version_id=v2)
    compute_exposure(conn, run, DAY2, building_version_id=v1)

    current = eh.current_rows(conn)
    for_day = [r for r in current if r[0] == DAY]
    for_day2 = [r for r in current if r[0] == DAY2]
    # columns: utc_date, poa, radius, version, profile, buildings, hotspots
    assert [(r[3], r[5]) for r in for_day] == [(v2, 2)] * 3
    assert [(r[3], r[5]) for r in for_day2] == [(v1, 1)] * 3
    assert eh.mart_rows(conn, version_id=v1) == [("6001", r, 1, 1) for r in eh.RADII]


@pytest.mark.db
def test_newer_version_with_nothing_exposed_hides_older_rows(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v1 = _simple_version(conn, date(2026, 10, 1))
    v2 = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v2, 1, eh.point(X0 + 50000, Y0), eh.MB_6001)
    eh.mark_loaded(conn, v2)
    eh.add_hotspot(conn, "H", X0, Y0)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, building_version_id=v1)
    second = compute_exposure(conn, run, DAY, building_version_id=v2)
    assert second.rows_written == 0
    assert eh.current_rows(conn) == []
    assert eh.mart_rows(conn, version_id=v1) == [("6001", r, 1, 1) for r in eh.RADII]


@pytest.mark.db
def test_default_version_is_newest_loaded(conn: psycopg.Connection[Any]) -> None:
    eh.add_standard_mesh_blocks(conn)
    _simple_version(conn, date(2026, 10, 1))
    v2 = _simple_version(conn, date(2026, 11, 1))
    v3 = eh.add_building_version(conn, date(2026, 12, 1))
    eh.add_building(conn, v3, 1, eh.point(X0 + 100, Y0), eh.MB_6001)
    eh.add_hotspot(conn, "H", X0, Y0)
    run = eh.start_run(conn)
    result = compute_exposure(conn, run, DAY)
    assert result.building_version_id == v2
    before = eh.mart_checksum(conn)
    with pytest.raises(ExposureError, match="not loaded"):
        compute_exposure(conn, run, DAY, building_version_id=v3)
    assert eh.mart_checksum(conn) == before


@pytest.mark.db
def test_no_loaded_version_raises(conn: psycopg.Connection[Any]) -> None:
    run = eh.start_run(conn)
    with pytest.raises(ExposureError, match="ref load-osm"):
        compute_exposure(conn, run, DAY)


@pytest.mark.db
def test_building_near_two_hotspots_counted_once(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(X0, Y0 + 400), eh.MB_6001)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "Ha", X0 - 300, Y0)
    eh.add_hotspot(conn, "Hb", X0 + 300, Y0)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == [("6001", r, 1, 2) for r in eh.RADII]


@pytest.mark.db
def test_polygon_edge_within_radius_counts(conn: psycopg.Connection[Any]) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.square(X0 + 1900, Y0, 2000), eh.MB_6001)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "H", X0, Y0)
    centroid, edge = conn.execute(
        "SELECT ST_Distance(ST_Centroid(b.geom), h.geom), ST_Distance(b.geom, h.geom) "
        "FROM ref.building b, core.hotspot h"
    ).fetchone() or (None, None)
    assert centroid > 1000
    assert edge < 1000
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == ALL_RADII_ONE_ONE


MB_6001_B = "50000000004"
# Midway between the first two vertices of a quad_segs=32 buffer, and between
# the first two of a quad_segs=8 buffer too.
INSCRIBED_GAP_BEARING = math.pi / 128
INSIDE_BY_M = 0.05


@pytest.mark.db
@pytest.mark.parametrize("radius_m", eh.RADII)
def test_building_between_inscribed_buffer_and_circle_counts(
    conn: psycopg.Connection[Any], radius_m: int
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    distance_m = radius_m - INSIDE_BY_M
    x = X0 + distance_m * math.cos(INSCRIBED_GAP_BEARING)
    y = Y0 + distance_m * math.sin(INSCRIBED_GAP_BEARING)
    eh.add_building(conn, v, 1, eh.point(x, y), eh.MB_6001)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "H", X0, Y0)
    # Precondition: inside the true circle, outside both inscribed buffer polygons.
    found = conn.execute(
        "SELECT ST_DWithin(b.geom, h.geom, %(r)s::double precision), "
        "ST_Intersects(b.geom, ST_Buffer(h.geom, %(r)s::double precision)), "
        "ST_Intersects(b.geom, ST_Buffer(h.geom, %(r)s::double precision, "
        "'quad_segs=32'::text)) FROM ref.building b, core.hotspot h",
        {"r": radius_m},
    ).fetchone()
    assert found == (True, False, False)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == [("6001", r, 1, 1) for r in eh.RADII if r >= radius_m]


@pytest.mark.db
def test_hotspot_near_two_mesh_blocks_of_one_postal_area_counted_once(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_standard_mesh_blocks(conn)
    eh.add_mesh_block(conn, MB_6001_B, "6001")
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(X0 + 300, Y0), eh.MB_6001)
    eh.add_building(conn, v, 2, eh.point(X0 - 300, Y0), MB_6001_B)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "H", X0, Y0)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == [("6001", r, 2, 1) for r in eh.RADII]


@pytest.mark.db
@pytest.mark.parametrize(
    ("instrument", "product", "confidence", "pct", "type_", "mask", "included"),
    [
        ("VIIRS", "NRT", "l", 25.0, None, "none", False),
        ("VIIRS", "NRT", "n", 50.0, None, "none", True),
        ("VIIRS", "NRT", "h", 90.0, None, "none", True),
        ("MODIS", "NRT", "29", 29.0, None, "none", False),
        ("MODIS", "NRT", "30", 30.0, None, "none", True),
        ("VIIRS", "SP", "n", 50.0, 0, "none", True),
        ("VIIRS", "SP", "n", 50.0, 1, "none", False),
        ("VIIRS", "SP", "n", 50.0, 2, "none", True),
        ("VIIRS", "SP", "n", 50.0, 3, "none", False),
        ("VIIRS", "NRT", "n", 50.0, None, "hotspot", False),
        ("VIIRS", "SP", "n", 50.0, 0, "hotspot", False),
        ("VIIRS", "SP", "n", 50.0, 2, "hotspot", False),
        ("VIIRS", "NRT", "n", 50.0, None, "building", True),
    ],
    ids=[
        "viirs_low",
        "viirs_nominal",
        "viirs_high",
        "modis_29",
        "modis_30",
        "sp_type_0",
        "sp_type_1",
        "sp_type_2",
        "sp_type_3",
        "nrt_in_mask",
        "sp_in_mask",
        "sp_type_2_in_mask",
        "building_in_mask_only",
    ],
)
def test_profile_filters(
    conn: psycopg.Connection[Any],
    instrument: str,
    product: str,
    confidence: str,
    pct: float,
    type_: int | None,
    mask: str,
    included: bool,
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(X0 + 500, Y0), eh.MB_6001)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(
        conn,
        "H",
        X0,
        Y0,
        instrument=instrument,
        product=product,
        confidence=confidence,
        confidence_pct=pct,
        type_=type_,
    )
    if mask == "hotspot":
        eh.add_mask_cell(conn, "c1", X0 - 500, Y0 - 500, X0 + 500, Y0 + 500)
    elif mask == "building":
        eh.add_mask_cell(conn, "c1", X0 + 400, Y0 - 100, X0 + 600, Y0 + 100)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == (ALL_RADII_ONE_ONE if included else [])


@pytest.mark.db
def test_rerun_is_byte_identical_and_drops_stale_rows(
    conn: psycopg.Connection[Any],
) -> None:
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    first = eh.mart_checksum(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_checksum(conn) == first
    conn.execute(
        "DELETE FROM core.hotspot WHERE hotspot_id = %s", (fixture.hotspots["H2"],)
    )
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == AFTER_DELETING_H2


@pytest.mark.db
def test_other_date_hotspot_ignored(conn: psycopg.Connection[Any]) -> None:
    eh.add_standard_mesh_blocks(conn)
    _simple_version(conn, date(2026, 11, 1))
    eh.add_hotspot(conn, "H", X0, Y0, day=DAY2)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    assert eh.mart_rows(conn) == []


@pytest.mark.db
def test_profiles_do_not_overwrite_each_other(conn: psycopg.Connection[Any]) -> None:
    eh.add_standard_mesh_blocks(conn)
    _simple_version(conn, date(2026, 11, 1))
    eh.add_hotspot(conn, "H", X0, Y0, confidence="l", confidence_pct=25.0)
    config = ExposureConfig(
        radii_m=eh.RADII,
        profiles={
            "default": load_config().profiles["default"],
            "loose": FilterProfile("loose", ("l", "n", "h"), 0.0, (), False),
        },
    )
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, config=config)
    assert eh.mart_rows(conn, profile="default") == []
    compute_exposure(conn, run, DAY, profile="loose", config=config)
    assert eh.mart_rows(conn, profile="loose") == ALL_RADII_ONE_ONE
    compute_exposure(conn, run, DAY, config=config)
    assert eh.mart_rows(conn, profile="loose") == ALL_RADII_ONE_ONE
    assert eh.current_rows(conn) == []


@pytest.mark.db
def test_unknown_profile_raises(conn: psycopg.Connection[Any]) -> None:
    eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    with pytest.raises(ExposureError, match="unknown filter profile"):
        compute_exposure(conn, run, DAY, profile="nope")
    computed = conn.execute("SELECT count(*) FROM mart.exposure_computed").fetchone()
    assert computed == (0,)
    assert eh.stored_counts(conn, run.run_id) == {}


@pytest.mark.db
def test_date_lock_blocks_compute(conn: psycopg.Connection[Any], db_dsn: str) -> None:
    eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    a = psycopg.connect(db_dsn)
    b = connect(db_dsn)
    errors: list[BaseException] = []

    def work() -> None:
        try:
            compute_exposure(b, run, DAY)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    t = threading.Thread(target=work, daemon=True)
    try:
        a.execute("SELECT pg_advisory_xact_lock(%s, %s)", date_lock_key(DAY))
        t.start()
        t.join(1.0)
        assert t.is_alive()
        a.commit()
        t.join(10.0)
        assert not t.is_alive()
        assert errors == []
    finally:
        a.close()
        t.join(10.0)
        b.close()


@pytest.mark.db
def test_failure_rolls_back_mart_and_counts(conn: psycopg.Connection[Any]) -> None:
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    before = eh.mart_checksum(conn)
    conn.execute(
        "DELETE FROM core.hotspot WHERE hotspot_id = %s", (fixture.hotspots["H2"],)
    )
    bogus = runlog.Run(run_id=str(uuid.uuid4()))
    with pytest.raises(LookupError):
        compute_exposure(conn, bogus, DAY)
    assert eh.mart_checksum(conn) == before
    assert bogus.counts == {}


@pytest.mark.db
def test_connection_guards(db_dsn: str, conn: psycopg.Connection[Any]) -> None:
    run = eh.start_run(conn)
    plain = psycopg.connect(db_dsn)
    try:
        with pytest.raises(RuntimeError, match="autocommit"):
            compute_exposure(plain, run, DAY)
    finally:
        plain.close()
    with conn.transaction():
        with pytest.raises(RuntimeError, match="transaction"):
            compute_exposure(conn, run, DAY)
    with pytest.raises(TypeError):
        compute_exposure(conn, run, datetime(2026, 1, 15))  # type: ignore[arg-type]


def test_transform_sql_percent_signs_are_placeholders() -> None:
    text = TRANSFORM_PATH.read_text()
    placeholder = re.compile(r"%\((\w+)\)s")
    assert text.count("%") == len(placeholder.findall(text))
    assert {m.group(1) for m in placeholder.finditer(text)} == {
        "utc_date",
        "building_version_id",
        "radii",
        "viirs_confidence",
        "modis_min_confidence_pct",
        "sp_excluded_types",
        "apply_static_mask",
    }


def test_wheel_ships_profiles_and_transform(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    done = subprocess.run(
        ["uv", "build", "--wheel", "--out-dir", str(tmp_path)],
        cwd=root,
        capture_output=True,
        text=True,
    )
    assert done.returncode == 0, done.stderr
    (wheel,) = tmp_path.glob("*.whl")
    with zipfile.ZipFile(wheel) as archive:
        names = archive.namelist()
    assert "fire_exposure/profiles.toml" in names
    assert "fire_exposure/sql/transforms/exposure_daily.sql" in names
