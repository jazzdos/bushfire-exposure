"""Tests for the publish data files and the in-memory site build."""

import csv
import io
import json
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

import exposure_helpers as eh
from fire_exposure import runlog
from fire_exposure.cli import build_app
from fire_exposure.exposure import TRANSFORM_PATH, compute_exposure, load_config
from fire_exposure.freshness import FRESHNESS_LIMIT
from fire_exposure.publish import (
    PublishResult,
    PublishTargetError,
    build_files,
    publish,
    site,
)
from fire_exposure.publish.queries import Snapshot, read_snapshot
from fire_exposure.publish.render import (
    CSV_COLUMNS,
    MAPLIBRE_CSS_URL,
    MAPLIBRE_JS_URL,
    dump_json,
    exposure_csv,
    hotspots_geojson,
    index_html,
    postal_areas_geojson,
    script_json,
    status_html,
    status_json,
)
from fire_exposure.publish.site import (
    HISTORY_PATTERN,
    LAYOUT_FILES,
    check_target,
    write_site,
)

DAY = eh.DAY
DAY2 = date(2026, 1, 16)
X0, Y0 = eh.X0, eh.Y0
DATA_FILES = {
    "data/exposure_latest.csv",
    "data/exposure_latest.geojson",
    "data/buffers_latest.geojson",
    "data/postal_areas.geojson",
}
NINE = [
    "utc_date",
    "poa_code_2021",
    "radius_m",
    "buildings_exposed",
    "hotspots",
    "abs_dwellings_exposed",
    "osm_buildings_per_dwelling",
    "filter_profile",
    "building_version_id",
]


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def add_postal_areas(conn: Any) -> None:
    """Big rectangular Postal Areas in EPSG:9473 around (X0, Y0)."""
    boxes = {
        "6001": (X0 - 5000, Y0 - 5000, X0 + 15000, Y0 + 5000),
        "6002": (X0 + 15000, Y0 - 5000, X0 + 30000, Y0 + 55000),
        "6003": (X0 - 5000, Y0 + 20000, X0 + 10000, Y0 + 35000),
    }
    for code, (x1, y1, x2, y2) in boxes.items():
        conn.execute(
            "INSERT INTO ref.postal_area (poa_code_2021, geom) "
            "VALUES (%s, ST_Multi(ST_MakeEnvelope(%s, %s, %s, %s, 9473)))",
            (code, x1, y1, x2, y2),
        )


def seeded(conn: Any) -> eh.HandFixture:
    add_postal_areas(conn)
    fixture = eh.seed_hand_fixture(conn)
    compute_exposure(
        conn, eh.start_run(conn), DAY, building_version_id=fixture.version_id
    )
    return fixture


def parse_csv(data: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(data.decode())))


def mart_current(conn: Any) -> list[tuple[Any, ...]]:
    return conn.execute(
        "SELECT utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots, "
        "abs_dwellings_exposed, osm_buildings_per_dwelling, filter_profile, "
        "building_version_id FROM mart.exposure_current "
        "ORDER BY utc_date, poa_code_2021, radius_m"
    ).fetchall()


def coords(geometry: Any) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []

    def walk(node: Any) -> None:
        if node and isinstance(node[0], int | float):
            out.append((node[0], node[1]))
        else:
            for child in node:
                walk(child)

    walk(geometry["coordinates"])
    return out


def test_layout_constants() -> None:
    assert "index.html" in LAYOUT_FILES
    assert "data/postal_areas.geojson" in LAYOUT_FILES
    assert re.match(HISTORY_PATTERN, "data/history/2026-01-15.csv")
    assert not re.match(HISTORY_PATTERN, "data/history/x.csv")


def test_csv_formatting() -> None:
    rows = [
        (date(2026, 1, 15), "6001", 1000, 2, 1, 3.0, None, "default", 7),
        (date(2026, 1, 15), "6002", 5000, 0, 0, 0.1, 0.5, "default", 7),
    ]
    lines = exposure_csv(rows).decode().split("\n")
    assert lines[0] == ",".join(CSV_COLUMNS)
    assert lines[1] == "2026-01-15,6001,1000,2,1,3.0,,default,7"
    assert lines[2] == "2026-01-15,6002,5000,0,0,0.1,0.5,default,7"
    assert lines[3] == ""


@pytest.mark.db
def test_file_set(conn: Any) -> None:
    seeded(conn)
    files = build_files(conn)
    history = {p for p in files if p.startswith("data/history/")}
    assert history == {"data/history/2026-01-15.csv"}
    assert set(files) - history == set(LAYOUT_FILES)
    assert DATA_FILES <= set(files)
    assert all(re.match(HISTORY_PATTERN, p) for p in history)


@pytest.mark.db
def test_csv_matches_mart(conn: Any) -> None:
    seeded(conn)
    files = build_files(conn)
    table = parse_csv(files["data/exposure_latest.csv"])
    assert table[0] == NINE
    assert CSV_COLUMNS == tuple(NINE)
    expected = mart_current(conn)
    assert len(table) - 1 == len(expected) > 0
    for got, want in zip(table[1:], expected, strict=True):
        assert got[0] == want[0].isoformat()
        assert got[1:5] == [str(v) for v in want[1:5]]
        assert float(got[5]) == want[5]
        assert got[6] == ("" if want[6] is None else repr(want[6]))
        assert got[7:] == [want[7], str(want[8])]
    assert files["data/history/2026-01-15.csv"] == files["data/exposure_latest.csv"]


def csv_properties(row: list[str]) -> dict[str, Any]:
    """A CSV row as the typed properties the GeoJSON carries."""
    return {
        "utc_date": row[0],
        "poa_code_2021": row[1],
        "radius_m": int(row[2]),
        "buildings_exposed": int(row[3]),
        "hotspots": int(row[4]),
        "abs_dwellings_exposed": float(row[5]),
        "osm_buildings_per_dwelling": float(row[6]) if row[6] else None,
        "filter_profile": row[7],
        "building_version_id": int(row[8]),
    }


@pytest.mark.db
def test_exposure_geojson(conn: Any) -> None:
    seeded(conn)
    files = build_files(conn)
    rows = parse_csv(files["data/exposure_latest.csv"])[1:]
    doc = json.loads(files["data/exposure_latest.geojson"])
    assert doc["type"] == "FeatureCollection"
    assert len(doc["features"]) == len(rows) > 0
    ext = conn.execute(
        "SELECT ST_XMin(e), ST_YMin(e), ST_XMax(e), ST_YMax(e) FROM "
        "(SELECT ST_Extent(ST_Transform(geom, 4326)) e FROM ref.postal_area) s"
    ).fetchone()
    tol = 1e-6
    for feature, row in zip(doc["features"], rows, strict=True):
        props = feature["properties"]
        assert list(props) == sorted(NINE)
        assert props == csv_properties(row)
        for name in (
            "radius_m",
            "buildings_exposed",
            "hotspots",
            "building_version_id",
        ):
            assert type(props[name]) is int
        assert type(props["abs_dwellings_exposed"]) is float
        points = coords(feature["geometry"])
        assert points
        for lon, lat in points:
            assert ext[0] - tol <= lon <= ext[2] + tol
            assert ext[1] - tol <= lat <= ext[3] + tol


@pytest.mark.db
def test_exposure_geojson_null_geometry_without_postal_area(conn: Any) -> None:
    seeded(conn)
    conn.execute("DELETE FROM ref.postal_area WHERE poa_code_2021 = '6003'")
    files = build_files(conn)
    rows = parse_csv(files["data/exposure_latest.csv"])[1:]
    features = json.loads(files["data/exposure_latest.geojson"])["features"]
    assert len(features) == len(rows)
    missing = [f for f in features if f["properties"]["poa_code_2021"] == "6003"]
    assert missing
    for feature, row in zip(features, rows, strict=True):
        assert feature["properties"] == csv_properties(row)
        assert (feature["geometry"] is None) == (row[1] == "6003")


@pytest.mark.db
def test_buffers_geojson(conn: Any) -> None:
    seeded(conn)
    doc = json.loads(build_files(conn)["data/buffers_latest.geojson"])
    radii = list(load_config().radii_m)
    assert [f["properties"]["radius_m"] for f in doc["features"]] == radii
    assert all(f["geometry"] is not None for f in doc["features"])
    assert [f["properties"]["hotspots"] for f in doc["features"]] == [3, 3, 3]


@pytest.mark.db
def test_buffer_null_geometry_without_passing_hotspots(conn: Any) -> None:
    fixture = seeded(conn)
    conn.execute("DELETE FROM core.hotspot")
    del fixture
    doc = json.loads(build_files(conn)["data/buffers_latest.geojson"])
    assert len(doc["features"]) == len(load_config().radii_m)
    for feature in doc["features"]:
        assert feature["geometry"] is None
        assert feature["properties"]["hotspots"] == 0


@pytest.mark.db
def test_newest_building_version_only(conn: Any) -> None:
    first = seeded(conn)
    v2 = eh.add_building_version(conn, date(2026, 12, 1))
    eh.add_building(conn, v2, 1, eh.point(X0 + 500, Y0), eh.MB_6001)
    eh.add_building(conn, v2, 2, eh.square(X0 + 3000, Y0, 10), eh.MB_6001)
    eh.mark_loaded(conn, v2)
    compute_exposure(conn, eh.start_run(conn), DAY, building_version_id=v2)
    assert v2 != first.version_id
    table = parse_csv(build_files(conn)["data/exposure_latest.csv"])
    assert len(table) > 1
    assert {row[8] for row in table[1:]} == {str(v2)}
    assert [tuple(r[1:3]) for r in table[1:]] == [
        (r[1], str(r[2])) for r in mart_current(conn)
    ]


@pytest.mark.db
def test_failing_hotspots_are_filtered(conn: Any) -> None:
    fixture = seeded(conn)
    baseline = build_files(conn)
    eh.add_hotspot(
        conn, "low", X0 + 2000, Y0 + 2000, confidence="l", confidence_pct=10.0
    )
    eh.add_mask_cell(conn, "cell", X0 + 39000, Y0 + 39000, X0 + 41000, Y0 + 41000)
    eh.add_hotspot(conn, "masked", X0 + 40000, Y0 + 40000, confidence="h")
    after = build_files(conn)
    assert (
        after["data/buffers_latest.geojson"] == baseline["data/buffers_latest.geojson"]
    )
    buffers = json.loads(after["data/buffers_latest.geojson"])["features"]
    assert [f["properties"]["hotspots"] for f in buffers] == [3, 3, 3]
    snap = read_snapshot(conn, load_config())
    assert {h[0] for h in snap.hotspots} == set(fixture.hotspots.values())
    points = json.loads(hotspots_geojson(snap))["features"]
    assert len(points) == 3
    for point in points:
        assert point["geometry"]["type"] == "Point"
        assert point["properties"]["acquired_at"].endswith("+00:00")
        assert set(point["properties"]) == {
            "acquired_at",
            "sensor",
            "confidence",
            "frp",
        }


def transform_passing_ids(conn: Any) -> set[str]:
    """The hotspot ids the exposure transform's own passing CTE selects."""
    text = TRANSFORM_PATH.read_text()
    found = re.search(r"passing AS NOT MATERIALIZED \(.*?\n\),\n", text, re.S)
    assert found is not None
    query = "WITH " + found.group(0).rstrip(",\n") + "\nSELECT hotspot_id FROM passing"
    profile = load_config().profiles["default"]
    rows = conn.execute(
        query,
        {
            "utc_date": DAY,
            "viirs_confidence": list(profile.viirs_confidence),
            "modis_min_confidence_pct": profile.modis_min_confidence_pct,
            "sp_excluded_types": list(profile.sp_excluded_types),
            "apply_static_mask": profile.apply_static_mask,
        },
    ).fetchall()
    return {r[0] for r in rows}


@pytest.mark.db
def test_publish_filter_matches_transform(conn: Any) -> None:
    fixture = seeded(conn)
    config = load_config()
    threshold = config.profiles["default"].modis_min_confidence_pct
    assert threshold == 30.0
    # Hotspots that must pass, besides the fixture's three (type NULL, VIIRS n).
    passing = {
        "modis_at": eh.add_hotspot(
            conn,
            "modis_at",
            X0 + 100,
            Y0 + 100,
            instrument="MODIS",
            confidence_pct=threshold,
        ),
        "modis_high": eh.add_hotspot(
            conn,
            "modis_high",
            X0 + 200,
            Y0 + 100,
            instrument="MODIS",
            confidence_pct=90.0,
        ),
        "type_2": eh.add_hotspot(conn, "type_2", X0 + 300, Y0 + 100, type_=2),
        "type_0": eh.add_hotspot(conn, "type_0", X0 + 400, Y0 + 100, type_=0),
        "viirs_h": eh.add_hotspot(conn, "viirs_h", X0 + 500, Y0 + 100, confidence="h"),
    }
    # Hotspots that must be dropped.
    failing = {
        "modis_below": eh.add_hotspot(
            conn,
            "modis_below",
            X0 + 100,
            Y0 + 200,
            instrument="MODIS",
            confidence_pct=threshold - 0.1,
        ),
        "type_1": eh.add_hotspot(conn, "type_1", X0 + 200, Y0 + 200, type_=1),
        "type_3": eh.add_hotspot(conn, "type_3", X0 + 300, Y0 + 200, type_=3),
        "viirs_l": eh.add_hotspot(
            conn, "viirs_l", X0 + 400, Y0 + 200, confidence="l", confidence_pct=10.0
        ),
    }
    eh.add_mask_cell(conn, "cell", X0 + 39000, Y0 + 39000, X0 + 41000, Y0 + 41000)
    failing["masked"] = eh.add_hotspot(
        conn, "masked", X0 + 40000, Y0 + 40000, confidence="h"
    )
    expected = set(fixture.hotspots.values()) | set(passing.values())
    assert expected.isdisjoint(failing.values())

    assert transform_passing_ids(conn) == expected
    snap = read_snapshot(conn, config)
    assert {h[0] for h in snap.hotspots} == expected
    points = json.loads(hotspots_geojson(snap))["features"]
    assert len(points) == len(expected)

    compute_exposure(
        conn, eh.start_run(conn), DAY, building_version_id=fixture.version_id
    )
    buffers = json.loads(build_files(conn)["data/buffers_latest.geojson"])["features"]
    assert [f["properties"]["hotspots"] for f in buffers] == [len(expected)] * len(
        config.radii_m
    )
    mart_max = conn.execute(
        "SELECT radius_m, max(hotspots) FROM mart.exposure_current "
        "GROUP BY radius_m ORDER BY radius_m"
    ).fetchall()
    for radius, most in mart_max:
        assert most <= len(expected), radius


@pytest.mark.db
def test_multiple_dates(conn: Any) -> None:
    fixture = seeded(conn)
    first = build_files(conn)
    day1_history = first["data/history/2026-01-15.csv"]
    day2_hotspot = eh.add_hotspot(conn, "d2", X0 + 100, Y0, day=DAY2)
    compute_exposure(
        conn, eh.start_run(conn, DAY2), DAY2, building_version_id=fixture.version_id
    )
    files = build_files(conn)

    history = {p for p in files if p.startswith("data/history/")}
    assert history == {"data/history/2026-01-15.csv", "data/history/2026-01-16.csv"}
    assert files["data/history/2026-01-15.csv"] == day1_history

    expected = mart_current(conn)
    for day, path in (
        (DAY, "data/history/2026-01-15.csv"),
        (DAY2, "data/history/2026-01-16.csv"),
    ):
        table = parse_csv(files[path])
        assert table[0] == NINE
        assert {r[0] for r in table[1:]} == {day.isoformat()}
        assert len(table) - 1 == len([r for r in expected if r[0] == day]) > 0

    latest = parse_csv(files["data/exposure_latest.csv"])
    assert latest[1:]
    assert {r[0] for r in latest[1:]} == {DAY2.isoformat()}
    assert files["data/exposure_latest.csv"] == files["data/history/2026-01-16.csv"]
    assert files["data/exposure_latest.csv"] != day1_history

    features = json.loads(files["data/exposure_latest.geojson"])["features"]
    assert len(features) == len(latest) - 1
    assert {f["properties"]["utc_date"] for f in features} == {DAY2.isoformat()}

    buffers = json.loads(files["data/buffers_latest.geojson"])["features"]
    assert [f["properties"]["hotspots"] for f in buffers] == [1, 1, 1]
    snap = read_snapshot(conn, load_config())
    assert snap.latest_date == DAY2
    assert {h[0] for h in snap.hotspots} == {day2_hotspot}


@pytest.mark.db
def test_privacy(conn: Any) -> None:
    seeded(conn)
    files = build_files(conn)
    pairs = conn.execute(
        "SELECT DISTINCT round(ST_X(p.geom)::numeric, 6), "
        "round(ST_Y(p.geom)::numeric, 6) FROM (SELECT (ST_DumpPoints("
        "ST_Transform(geom, 4326))).geom AS geom FROM ref.building) p"
    ).fetchall()
    assert len(pairs) >= 6
    for path, data in files.items():
        text = data.decode()
        assert "osm_id" not in text, path
        for lon, lat in pairs:
            assert f"[{float(lon)!r},{float(lat)!r}]" not in text, path
        if path.endswith(".geojson"):
            for feature in json.loads(text)["features"]:
                geometry = feature["geometry"]
                assert geometry is None or geometry["type"] in {
                    "Polygon",
                    "MultiPolygon",
                }


@pytest.mark.db
def test_privacy_covers_index_page(conn: Any) -> None:
    seeded(conn)
    text = build_files(conn)["index.html"].decode()
    assert "osm_id" not in text
    assert "ref.building" not in text
    assert "building.geojson" not in text
    block = embedded_json(text, "hotspots")
    for feature in block["features"]:
        assert feature["geometry"]["type"] == "Point"
        assert set(feature["properties"]) == {
            "acquired_at",
            "sensor",
            "confidence",
            "frp",
        }


@pytest.mark.db
def test_deterministic(conn: Any) -> None:
    seeded(conn)
    assert build_files(conn) == build_files(conn)


@pytest.mark.db
def test_empty_mart(conn: Any) -> None:
    files = build_files(conn)
    assert set(files) == set(LAYOUT_FILES)
    assert parse_csv(files["data/exposure_latest.csv"]) == [NINE]
    assert json.loads(files["data/exposure_latest.geojson"]) == {
        "type": "FeatureCollection",
        "features": [],
    }
    buffers = json.loads(files["data/buffers_latest.geojson"])["features"]
    assert [f["properties"] for f in buffers] == [
        {"radius_m": r, "hotspots": 0} for r in load_config().radii_m
    ]
    assert all(f["geometry"] is None for f in buffers)
    assert json.loads(files["data/postal_areas.geojson"]) == {
        "type": "FeatureCollection",
        "features": [],
    }


@pytest.mark.db
def test_postal_areas_geojson(conn: Any) -> None:
    seeded(conn)
    doc = json.loads(build_files(conn)["data/postal_areas.geojson"])
    assert doc["type"] == "FeatureCollection"
    total = conn.execute("SELECT count(*) FROM ref.postal_area").fetchone()[0]
    assert len(doc["features"]) == total > 0
    codes = [
        r[0]
        for r in conn.execute(
            "SELECT poa_code_2021 FROM ref.postal_area ORDER BY poa_code_2021"
        )
    ]
    assert [f["properties"]["poa_code_2021"] for f in doc["features"]] == codes
    for feature, code in zip(doc["features"], codes, strict=True):
        assert feature["type"] == "Feature"
        assert feature["properties"] == {"poa_code_2021": code}
        assert feature["geometry"] is not None
        assert feature["geometry"]["type"] in {"Polygon", "MultiPolygon"}


@pytest.mark.db
def test_postal_areas_geojson_includes_area_without_exposure(conn: Any) -> None:
    seeded(conn)
    far = 500000
    conn.execute(
        "INSERT INTO ref.postal_area (poa_code_2021, geom) "
        "VALUES ('6999', ST_Multi(ST_MakeEnvelope(%s, %s, %s, %s, 9473)))",
        (X0 + far, Y0 + far, X0 + far + 1000, Y0 + far + 1000),
    )
    files = build_files(conn)
    features = json.loads(files["data/postal_areas.geojson"])["features"]
    assert "6999" in [f["properties"]["poa_code_2021"] for f in features]
    csv_codes = {r[1] for r in parse_csv(files["data/exposure_latest.csv"])[1:]}
    assert "6999" not in csv_codes


@pytest.mark.db
def test_postal_areas_geojson_coordinate_precision(conn: Any) -> None:
    seeded(conn)
    raw = build_files(conn)["data/postal_areas.geojson"]
    assert not re.search(r"\d\.\d{7,}", raw.decode())
    ext = conn.execute(
        "SELECT ST_XMin(e), ST_YMin(e), ST_XMax(e), ST_YMax(e) FROM "
        "(SELECT ST_Extent(ST_Transform(geom, 4326)) e FROM ref.postal_area) s"
    ).fetchone()
    tol = 1e-6
    for feature in json.loads(raw)["features"]:
        points = coords(feature["geometry"])
        assert points
        for lon, lat in points:
            assert round(lon, 6) == lon
            assert round(lat, 6) == lat
            assert ext[0] - tol <= lon <= ext[2] + tol
            assert ext[1] - tol <= lat <= ext[3] + tol


@pytest.mark.db
def test_postal_areas_geojson_without_exposure(conn: Any) -> None:
    add_postal_areas(conn)
    files = build_files(conn)
    assert len(json.loads(files["data/postal_areas.geojson"])["features"]) == 3
    assert json.loads(files["data/exposure_latest.geojson"])["features"] == []


def test_postal_areas_geojson_render() -> None:
    geometry = (
        '{"type":"Polygon","coordinates":'
        "[[[116.0,-32.0],[116.1,-32.0],[116.1,-32.1],[116.0,-32.0]]]}"
    )
    out = postal_areas_geojson(
        make_snapshot(postal_areas=[("6001", geometry), ("6002", None)])
    )
    expected = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"poa_code_2021": "6001"},
                "geometry": json.loads(geometry),
            },
            {
                "type": "Feature",
                "properties": {"poa_code_2021": "6002"},
                "geometry": None,
            },
        ],
    }
    assert out == dump_json(expected)
    assert b'"geometry":null' in out


PERTH_STARTED = datetime(2026, 1, 15, 5, 30, tzinfo=UTC)
PERTH_FINISHED = datetime(2026, 1, 15, 5, 45, tzinfo=UTC)


def embedded_json(page: str, block_id: str) -> Any:
    """Extract and parse the inline JSON script block with the given id."""
    found = re.search(
        rf'<script id="{block_id}" type="application/json">(.*?)</script>',
        page,
        re.S,
    )
    assert found is not None, block_id
    return json.loads(found.group(1))


def visible_text(page: str) -> str:
    """The page with every script and style element removed."""
    return re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S)


def make_snapshot(**overrides: Any) -> Snapshot:
    fields: dict[str, Any] = {
        "rows": [],
        "latest_date": None,
        "poa_features": [],
        "postal_areas": [],
        "buffers": [(r, 0, None) for r in (1000, 5000, 10000)],
        "hotspots": [],
        "radii": (1000, 5000, 10000),
        "last_daily_run": None,
        "newest_hotspot": None,
        "freshness_limit_hours": 36,
        "verify_rows": [],
    }
    fields.update(overrides)
    return Snapshot(**fields)


def hotspot_row(sensor: str = "VIIRS_NOAA20") -> tuple[Any, ...]:
    return (
        "h1",
        datetime(2026, 1, 15, 5, 30, tzinfo=UTC),
        sensor,
        "n",
        3.5,
        '{"type":"Point","coordinates":[116.0,-32.0]}',
    )


def seed_status(conn: Any) -> Any:
    run = runlog.start(conn, "daily", DAY, environ={})
    runlog.finish(conn, run)
    conn.execute(
        "UPDATE meta.run SET started_at = %s, finished_at = %s WHERE run_id = %s",
        (PERTH_STARTED, PERTH_FINISHED, run.run_id),
    )
    # A newer manual run must not count as the last daily run.
    runlog.finish(conn, runlog.start(conn, "manual", DAY, environ={}))
    verify = (
        "INSERT INTO meta.verify (run_id, window_start, window_end, sensor, "
        "firms_count, dea_count, matched, match_rate, outcome) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
    )
    rows = [
        # An older window, and a superseded row for the newest window.
        (date(2026, 1, 1), date(2026, 1, 8), "AAA_OLD", 10, 10, 10, 1.0, "pass"),
        (date(2026, 1, 8), date(2026, 1, 15), "VIIRS_SNPP", 5, 5, 1, 0.2, "advisory"),
        (date(2026, 1, 8), date(2026, 1, 15), "VIIRS_SNPP", 10, 8, 9, 0.9, "pass"),
        (
            date(2026, 1, 8),
            date(2026, 1, 15),
            "MODIS",
            None,
            None,
            None,
            None,
            "missed",
        ),
    ]
    for r in rows:
        conn.execute(verify, (run.run_id, *r))
    return run


def test_index_page_strings() -> None:
    page = index_html(make_snapshot(latest_date=DAY, hotspots=[hotspot_row()]))
    text = visible_text(page)
    for needle in (
        "OpenStreetMap contributors",
        "ODbL",
        "NASA FIRMS",
        "Australian Bureau of Statistics",
        "CC BY 4.0",
        "not warnings",
    ):
        assert needle in text, needle
    assert f'href="{MAPLIBRE_CSS_URL}"' in page
    assert f'src="{MAPLIBRE_JS_URL}"' in page
    assert "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.js" in page
    assert "https://unpkg.com/maplibre-gl@4.7.1/dist/maplibre-gl.css" in page
    assert "https://tile.openstreetmap.org/{z}/{x}/{y}.png" in page
    assert 'name="viewport"' in page
    assert "data/exposure_latest.geojson" in page
    assert "data/buffers_latest.geojson" in page
    assert "Adapted from Bushfire/src/bushfire/warning/webmap.py at 4fcbdce" in page
    assert "integrity=" not in page
    assert embedded_json(page, "config") == {
        "latest_date": "2026-01-15",
        "radii": [1000, 5000, 10000],
    }


def test_index_page_awst_window() -> None:
    text = visible_text(index_html(make_snapshot(latest_date=DAY)))
    assert "2026-01-15" in text
    assert "2026-01-15 08:00 AWST" in text
    assert "2026-01-16 08:00 AWST" in text


def test_index_page_no_data_yet() -> None:
    page = index_html(make_snapshot())
    assert "no data yet" in visible_text(page).lower()
    assert embedded_json(page, "config")["latest_date"] is None
    assert embedded_json(page, "hotspots") == {
        "type": "FeatureCollection",
        "features": [],
    }
    assert 'id="map"' in page


def test_script_json_cannot_close_the_script() -> None:
    nasty = {"title": "</script><script>alert(1)</script>", "n": "<!--"}
    escaped = script_json(nasty)
    assert "<" not in escaped
    assert "\\u003c" in escaped
    assert json.loads(escaped) == nasty


def test_hotspot_block_cannot_break_out() -> None:
    snap = make_snapshot(latest_date=DAY, hotspots=[hotspot_row("</script><b>x</b>")])
    page = index_html(snap)
    block = re.search(
        r'<script id="hotspots" type="application/json">(.*?)</script>', page, re.S
    )
    assert block is not None
    assert "<" not in block.group(1)
    parsed = embedded_json(page, "hotspots")
    assert parsed["features"][0]["properties"]["sensor"] == "</script><b>x</b>"
    assert parsed == json.loads(hotspots_geojson(snap))


@pytest.mark.db
def test_index_page_through_build_files(conn: Any) -> None:
    seeded(conn)
    page = build_files(conn)["index.html"].decode()
    text = visible_text(page)
    for needle in ("OpenStreetMap contributors", "ODbL", "NASA FIRMS"):
        assert needle in text
    assert "maplibre-gl@4.7.1" in page
    hotspots = embedded_json(page, "hotspots")
    snap = read_snapshot(conn, load_config())
    assert snap.latest_date == DAY
    assert len(hotspots["features"]) == len(snap.hotspots) == 3
    assert hotspots == json.loads(hotspots_geojson(snap))
    for feature in hotspots["features"]:
        assert "osm_id" not in feature["properties"]
    assert embedded_json(page, "config")["radii"] == list(load_config().radii_m)


@pytest.mark.db
def test_hotspot_block_has_only_latest_date(conn: Any) -> None:
    fixture = seeded(conn)
    eh.add_hotspot(conn, "d2", X0 + 100, Y0, day=DAY2)
    compute_exposure(
        conn, eh.start_run(conn, DAY2), DAY2, building_version_id=fixture.version_id
    )
    page = build_files(conn)["index.html"].decode()
    features = embedded_json(page, "hotspots")["features"]
    assert len(features) == 1
    assert features[0]["properties"]["acquired_at"].startswith("2026-01-16")


@pytest.mark.db
def test_status_json_seeded(conn: Any) -> None:
    seeded(conn)
    seed_status(conn)
    raw = build_files(conn)["status.json"]
    assert raw.endswith(b"\n")
    doc = json.loads(raw)
    assert (
        raw == (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode()
    )
    newest = conn.execute("SELECT max(acquired_at) FROM core.hotspot").fetchone()[0]
    assert doc["latest_date"] == "2026-01-15"
    assert doc["last_daily_run"] == {
        "partition_date": "2026-01-15",
        "status": "succeeded",
        "failed_step": None,
        "started_at": "2026-01-15T05:30:00+00:00",
        "finished_at": "2026-01-15T05:45:00+00:00",
    }
    assert doc["freshness"] == {
        "newest_hotspot_at": newest.astimezone(UTC).isoformat(),
        "limit_hours": int(FRESHNESS_LIMIT.total_seconds() // 3600),
    }
    assert doc["freshness"]["limit_hours"] == 36
    assert doc["dea_verify"] == {
        "window_start": "2026-01-08",
        "window_end": "2026-01-15",
        "rows": [
            {
                "window_start": "2026-01-08",
                "window_end": "2026-01-15",
                "sensor": "MODIS",
                "firms_count": None,
                "dea_count": None,
                "matched": None,
                "match_rate": None,
                "outcome": "missed",
            },
            {
                "window_start": "2026-01-08",
                "window_end": "2026-01-15",
                "sensor": "VIIRS_SNPP",
                "firms_count": 10,
                "dea_count": 8,
                "matched": 9,
                "match_rate": 0.9,
                "outcome": "pass",
            },
        ],
    }
    assert "run_id" not in raw.decode()
    assert "git_sha" not in raw.decode()


@pytest.mark.db
def test_status_json_nothing_seeded(conn: Any) -> None:
    doc = json.loads(build_files(conn)["status.json"])
    assert doc == {
        "dea_verify": None,
        "freshness": {"limit_hours": 36, "newest_hotspot_at": None},
        "last_daily_run": None,
        "latest_date": None,
    }


@pytest.mark.db
def test_status_html_shows_awst(conn: Any) -> None:
    seeded(conn)
    seed_status(conn)
    page = build_files(conn)["status.html"].decode()
    text = visible_text(page)
    assert "2026-01-15 13:30 AWST" in text
    assert "2026-01-15 13:45 AWST" in text
    assert "VIIRS_SNPP" in text
    assert "0.9" in text
    assert 'href="index.html"' in page
    for needle in (
        "NASA FIRMS",
        "LANCE",
        "EOSDIS",
        "Geoscience Australia",
        "CC BY 4.0",
    ):
        assert needle in text, needle


def test_status_html_escapes_and_is_deterministic() -> None:
    run = (DAY, "failed", "<img src=x>", PERTH_STARTED, None)
    snap = make_snapshot(
        latest_date=DAY, last_daily_run=run, newest_hotspot=PERTH_STARTED
    )
    page = status_html(snap)
    assert "<img src=x>" not in page
    assert "&lt;img src=x&gt;" in page
    assert 'data-newest="2026-01-15T05:30:00+00:00"' in page
    assert page == status_html(snap)
    assert "13:30 AWST" in page


def test_status_pure_with_nothing() -> None:
    snap = make_snapshot()
    assert json.loads(status_json(snap))["dea_verify"] is None
    assert "No daily run" in visible_text(status_html(snap))


@pytest.mark.db
def test_no_publish_timestamp(conn: Any) -> None:
    seeded(conn)
    seed_status(conn)
    first = build_files(conn)
    second = build_files(conn)
    assert first == second
    for path, data in first.items():
        assert "generated" not in data.decode().lower(), path


@pytest.mark.db
def test_empty_mart_page_says_no_data(conn: Any) -> None:
    files = build_files(conn)
    assert "no data yet" in visible_text(files["index.html"].decode()).lower()
    assert "maplibre-gl@4.7.1" in files["index.html"].decode()


# ---- writing the site to disk ----


def tree(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def tree_entries(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


SMALL_SITE = {
    "index.html": b"<html></html>",
    "status.json": b"{}\n",
    "data/exposure_latest.csv": b"a\n",
    "data/history/2026-01-15.csv": b"a\n",
}


def write_layout(out: Path) -> None:
    for rel in [
        *LAYOUT_FILES,
        "data/history/2026-01-15.csv",
        "data/history/2026-01-16.csv",
    ]:
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"old")


@pytest.mark.db
def test_publish_writes_exact_file_set(conn: Any, tmp_path: Path) -> None:
    seeded(conn)
    out = tmp_path / "site"
    result = publish(conn, out)
    assert isinstance(result, PublishResult)
    expected = {*LAYOUT_FILES, "data/history/2026-01-15.csv"}
    found = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    assert found == expected
    assert set(result.files) == expected
    assert result.latest_date == DAY
    assert [p.name for p in tmp_path.iterdir()] == ["site"]


@pytest.mark.db
def test_publish_is_byte_identical_and_replaces(conn: Any, tmp_path: Path) -> None:
    seeded(conn)
    publish(conn, tmp_path / "one")
    publish(conn, tmp_path / "two")
    assert tree(tmp_path / "one") == tree(tmp_path / "two")
    (tmp_path / "one" / "data" / "history" / "2026-01-15.csv").write_bytes(b"x")
    publish(conn, tmp_path / "one")
    assert tree(tmp_path / "one") == tree(tmp_path / "two")
    assert sorted(p.name for p in tmp_path.iterdir()) == ["one", "two"]


@pytest.mark.db
def test_publish_refuses_foreign_file_before_reading(conn: Any, tmp_path: Path) -> None:
    seeded(conn)
    out = tmp_path / "site"
    out.mkdir()
    (out / "notes.txt").write_text("keep")
    before = tree_entries(out)
    with pytest.raises(PublishTargetError, match="notes.txt"):
        publish(conn, out)
    assert tree_entries(out) == before
    assert (out / "notes.txt").read_text() == "keep"
    assert [p.name for p in tmp_path.iterdir()] == ["site"]


def test_target_that_is_a_file_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "site"
    out.write_text("not a directory")
    with pytest.raises(PublishTargetError):
        check_target(out)
    with pytest.raises(PublishTargetError):
        write_site(SMALL_SITE, out)
    assert out.read_text() == "not a directory"


def test_target_that_is_a_symlink_is_refused(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    link = tmp_path / "site"
    link.symlink_to(real)
    with pytest.raises(PublishTargetError):
        check_target(link)


def test_foreign_entries_are_named_relative_to_out(tmp_path: Path) -> None:
    out = tmp_path / "site"
    write_layout(out)
    (out / "data" / "history" / "notes.csv").write_text("x")
    with pytest.raises(PublishTargetError, match=r"data/history/notes\.csv"):
        check_target(out)


def test_foreign_directory_is_refused(tmp_path: Path) -> None:
    out = tmp_path / "site"
    (out / "extra").mkdir(parents=True)
    with pytest.raises(PublishTargetError, match="extra"):
        check_target(out)


def test_symlink_inside_target_is_foreign(tmp_path: Path) -> None:
    out = tmp_path / "site"
    out.mkdir()
    outside = tmp_path / "outside.html"
    outside.write_text("x")
    (out / "index.html").symlink_to(outside)
    with pytest.raises(PublishTargetError, match="index.html"):
        check_target(out)
    assert outside.read_text() == "x"


def test_check_target_allows_previous_layout_and_empty(tmp_path: Path) -> None:
    check_target(tmp_path / "missing")
    empty = tmp_path / "empty"
    empty.mkdir()
    check_target(empty)
    out = tmp_path / "site"
    write_layout(out)
    check_target(out)


def test_write_site_creates_parent_and_sets_modes(tmp_path: Path) -> None:
    out = tmp_path / "a" / "b" / "site"
    write_site(SMALL_SITE, out)
    assert tree(out) == SMALL_SITE
    assert (out.stat().st_mode & 0o777) == 0o755
    assert ((out / "index.html").stat().st_mode & 0o777) == 0o644
    assert [p.name for p in out.parent.iterdir()] == ["site"]


def test_write_site_replaces_previous_layout(tmp_path: Path) -> None:
    out = tmp_path / "site"
    write_layout(out)
    write_site(SMALL_SITE, out)
    assert tree(out) == SMALL_SITE


def test_write_site_dot_out_inside_previous_publish(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "site"
    write_layout(out)
    monkeypatch.chdir(out)
    write_site(SMALL_SITE, Path("."))
    assert tree(out) == SMALL_SITE
    assert [p.name for p in tmp_path.iterdir()] == ["site"]


def test_write_site_relative_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    write_site(SMALL_SITE, Path("rel") / "site")
    assert tree(tmp_path / "rel" / "site") == SMALL_SITE
    assert [p.name for p in (tmp_path / "rel").iterdir()] == ["site"]


def test_target_without_a_name_is_refused(tmp_path: Path) -> None:
    root = Path(tmp_path.anchor)
    with pytest.raises(PublishTargetError, match="no directory name"):
        check_target(root)
    with pytest.raises(PublishTargetError, match="no directory name"):
        write_site(SMALL_SITE, root)


def test_write_failure_keeps_previous_site_and_removes_staging(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "site"
    write_layout(out)
    before = tree(out)
    real = Path.write_bytes
    calls = {"n": 0}

    def flaky(self: Path, data: bytes) -> int:
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("disk full")
        return real(self, data)

    monkeypatch.setattr(Path, "write_bytes", flaky)
    with pytest.raises(OSError, match="disk full"):
        write_site(SMALL_SITE, out)
    monkeypatch.undo()
    assert calls["n"] == 2
    assert tree(out) == before
    assert [p.name for p in tmp_path.iterdir()] == ["site"]


def test_publish_checks_target_before_building(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "site"
    out.write_text("file")

    def boom(conn: Any) -> Any:
        raise AssertionError("built the site for a bad target")

    monkeypatch.setattr(site, "build_site", boom)
    with pytest.raises(PublishTargetError):
        publish(None, out)  # type: ignore[arg-type]


# ---- the command ----


def run_publish(*args: str) -> Any:
    return CliRunner().invoke(build_app(), ["publish", *args])


@pytest.mark.db
def test_cli_publishes(conn: Any, db_dsn: str, tmp_path: Path) -> None:
    seeded(conn)
    conn.commit()
    out = tmp_path / "site"
    result = run_publish("--out", str(out), "--dsn", db_dsn)
    assert result.exit_code == 0, result.output
    lines = result.output.splitlines()
    assert lines == [
        f"published 8 files to {out}",
        "latest date: 2026-01-15",
    ]
    assert len(tree(out)) == 8


def test_cli_requires_out(db_dsn: str) -> None:
    result = run_publish("--dsn", db_dsn)
    assert result.exit_code == 2


def test_cli_requires_dsn(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = run_publish("--out", str(tmp_path / "site"))
    assert result.exit_code == 2
    assert "a database DSN is required" in result.output


def test_cli_foreign_target_exits_2_without_connecting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from fire_exposure.cli import publish as cli_publish

    def boom(dsn: str) -> Any:
        raise AssertionError("opened a connection for a bad target")

    monkeypatch.setattr(cli_publish, "connect", boom)
    out = tmp_path / "site"
    out.mkdir()
    (out / "notes.txt").write_text("keep")
    result = run_publish("--out", str(out), "--dsn", "postgresql://u@h:1/db")
    assert result.exit_code == 2
    assert "notes.txt" in result.output
    assert (out / "notes.txt").read_text() == "keep"


def test_cli_unreachable_database_hides_the_password(tmp_path: Path) -> None:
    dsn = "postgresql://u:s3cretpw@127.0.0.1:1/db?connect_timeout=1"
    out = tmp_path / "site"
    result = run_publish("--out", str(out), "--dsn", dsn)
    assert result.exit_code == 1
    assert "s3cretpw" not in result.output
    assert dsn not in result.output
    assert not out.exists()


EMERGENCY_LINK = '<a href="https://www.emergency.wa.gov.au/">Emergency WA</a>'
EMERGENCY_NOTICE_RE = re.compile(
    r'<p class="emergency" id="emergency-wa-notice">.*?</p>', re.S
)


def assert_emergency_notice(page: str, *, before: tuple[str, ...]) -> None:
    assert page.count(EMERGENCY_LINK) == 1
    assert 'id="emergency-wa-notice"' in page
    found = EMERGENCY_NOTICE_RE.search(page)
    assert found is not None
    assert "muted" not in found.group(0)
    text = visible_text(page)
    for phrase in (
        "satellite hotspots",
        "about a day old",
        "not fire warnings",
        "current incidents and warnings",
    ):
        assert phrase in text
    for marker in before:
        assert page.index('id="emergency-wa-notice"') < page.index(marker)


def test_index_page_emergency_wa_notice() -> None:
    pages = [
        index_html(make_snapshot(latest_date=DAY, hotspots=[hotspot_row()])),
        index_html(make_snapshot()),
    ]
    for page in pages:
        assert_emergency_notice(page, before=('id="controls"', 'id="mapwrap"'))


def test_status_page_emergency_wa_notice() -> None:
    pages = [
        status_html(make_snapshot()),
        status_html(make_snapshot(latest_date=DAY)),
    ]
    for page in pages:
        assert_emergency_notice(page, before=("<h2>Last daily run</h2>",))


def test_emergency_notice_same_on_both_pages() -> None:
    index = EMERGENCY_NOTICE_RE.search(index_html(make_snapshot()))
    status = EMERGENCY_NOTICE_RE.search(status_html(make_snapshot()))
    assert index is not None
    assert status is not None
    assert index.group(0) == status.group(0)
