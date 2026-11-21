"""Helpers for the exposure tests: build buildings, hotspots and the hand fixture.

Coordinates are EPSG:9473 metres around (X0, Y0), about 115.92 E 32.16 S.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from typing import Any

import psycopg
from psycopg import sql

from fire_exposure import runlog
from fire_exposure.db import connect, migrate

DAY = date(2026, 1, 15)
X0 = -1_500_000.0
Y0 = -3_600_000.0
MB_6001, MB_6002, MB_6003 = "50000000001", "50000000002", "50000000003"
RADII = (1000, 5000, 10000)

_PK_ORDER = "utc_date, filter_profile, building_version_id, poa_code_2021, radius_m"


def migrated(dsn: str) -> psycopg.Connection[Any]:
    """Return an autocommit connection to a database with every migration applied."""
    conn = connect(dsn)
    migrate(conn)
    return conn


def point(x: float, y: float) -> str:
    return f"POINT({x!r} {y!r})"


def square(cx: float, cy: float, side: float) -> str:
    h = side / 2
    corners = [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h)]
    corners.append(corners[0])
    ring = ", ".join(f"{x!r} {y!r}" for x, y in corners)
    return f"POLYGON(({ring}))"


def add_mesh_block(
    conn: psycopg.Connection[Any],
    mb_code: str,
    poa_code: str,
    *,
    dwellings: int = 1,
    geom: str | None = None,
) -> None:
    """Insert a mesh block; `geom` is optional WKT in EPSG:9473 (NULL by default)."""
    conn.execute(
        "INSERT INTO ref.mesh_block (mb_code_2021, mb_category, state_code, "
        "dwellings, persons, poa_code_2021, geom) "
        "VALUES (%s, 'Residential', '5', %s, 1, %s, "
        "CASE WHEN %s::text IS NULL THEN NULL "
        "ELSE ST_Multi(ST_GeomFromText(%s, 9473)) END)",
        (mb_code, dwellings, poa_code, geom, geom),
    )


def add_mesh_block_sql(
    conn: psycopg.Connection[Any],
    mb_code: str,
    poa_code: str,
    dwellings: int,
    geom_sql: str,
    params: tuple[Any, ...] = (),
) -> None:
    """Insert a mesh block whose geometry is the SQL expression `geom_sql`."""
    conn.execute(
        "INSERT INTO ref.mesh_block (mb_code_2021, mb_category, state_code, "
        "dwellings, persons, poa_code_2021, geom) "
        f"VALUES (%s, 'Residential', '5', %s, 1, %s, {geom_sql})",
        (mb_code, dwellings, poa_code, *params),
    )


def add_standard_mesh_blocks(conn: psycopg.Connection[Any]) -> None:
    add_mesh_block(conn, MB_6001, "6001")
    add_mesh_block(conn, MB_6002, "6002")
    add_mesh_block(conn, MB_6003, "6003")


def add_building_version(conn: psycopg.Connection[Any], extract_date: date) -> int:
    """Insert an unloaded building version and its partition; return the id."""
    source = hashlib.sha256(f"{extract_date}:{uuid.uuid4()}".encode()).hexdigest()
    filtered = hashlib.sha256(f"{extract_date}:{uuid.uuid4()}".encode()).hexdigest()
    row = conn.execute(
        "INSERT INTO ref.building_version (extract_date, source_sha256, "
        "filtered_sha256) VALUES (%s, %s, %s) RETURNING version_id",
        (extract_date, source, filtered),
    ).fetchone()
    assert row is not None
    version_id: int = row[0]
    part = sql.Identifier("ref", f"building_v{version_id}")
    conn.execute(
        sql.SQL("CREATE TABLE {} PARTITION OF ref.building FOR VALUES IN ({})").format(
            part, sql.Literal(version_id)
        )
    )
    conn.execute(
        sql.SQL("CREATE INDEX {} ON {} USING gist (geom)").format(
            sql.Identifier(f"building_v{version_id}_geom_gist"), part
        )
    )
    return version_id


def add_building(
    conn: psycopg.Connection[Any],
    version_id: int,
    osm_id: int,
    geom: str | bytes,
    mb_code: str | None,
    *,
    osm_type: str | None = None,
) -> None:
    if isinstance(geom, str):
        expr = "ST_GeomFromText(%s, 9473)"
        default_type = "n" if geom.startswith("POINT") else "w"
    else:
        expr = "ST_SetSRID(ST_GeomFromWKB(%s), 9473)"
        default_type = "w"
    conn.execute(
        "INSERT INTO ref.building (version_id, osm_type, osm_id, building, geom, "
        f"mb_code_2021) VALUES (%s, %s, %s, 'yes', {expr}, %s)",
        (version_id, osm_type or default_type, osm_id, geom, mb_code),
    )


def mark_loaded(conn: psycopg.Connection[Any], version_id: int) -> None:
    conn.execute(
        "UPDATE ref.building_version SET row_count = "
        "(SELECT count(*) FROM ref.building WHERE version_id = %s) "
        "WHERE version_id = %s",
        (version_id, version_id),
    )


def add_hotspot(
    conn: psycopg.Connection[Any],
    label: str,
    x: float,
    y: float,
    *,
    day: date = DAY,
    instrument: str = "VIIRS",
    product: str = "NRT",
    confidence: str = "n",
    confidence_pct: float = 50.0,
    type_: int | None = None,
    sensor: str | None = None,
) -> str:
    """Insert one hotspot (and its slice row if needed); return its id."""
    if sensor is None:
        if instrument == "MODIS":
            sensor = "MODIS"
        else:
            sensor = "VIIRS_NOAA20" if product == "NRT" else "VIIRS_SNPP"
    conn.execute(
        "INSERT INTO core.hotspot_slice (sensor, utc_date, product, source, "
        "version, sha256, row_count) VALUES (%s, %s, %s, %s, '2', %s, 0) "
        "ON CONFLICT DO NOTHING",
        (sensor, day, product, f"{sensor}_{product}", "0" * 64),
    )
    stored = conn.execute(
        "SELECT product FROM core.hotspot_slice WHERE sensor = %s AND utc_date = %s",
        (sensor, day),
    ).fetchone()
    assert stored is not None and stored[0] == product
    hotspot_id = hashlib.sha1(label.encode()).hexdigest()  # noqa: S324
    acquired = datetime.combine(day, time(5, 30), tzinfo=UTC)
    conn.execute(
        "INSERT INTO core.hotspot (hotspot_id, sensor, utc_date, longitude, "
        "latitude, acquired_at, instrument, satellite, confidence, "
        "confidence_pct, frp, scan, track, daynight, version, type, geom) "
        "SELECT %(id)s, %(sensor)s, %(day)s, ST_X(t.g), ST_Y(t.g), %(acq)s, "
        "%(instr)s, 'N', %(conf)s, %(pct)s, 10, 0.4, 0.4, 'D', %(ver)s, %(type)s, "
        "p.g "
        "FROM (SELECT ST_SetSRID(ST_MakePoint(%(x)s, %(y)s), 9473) AS g) p, "
        "LATERAL (SELECT ST_Transform(p.g, 4326) AS g) t",
        {
            "id": hotspot_id,
            "sensor": sensor,
            "day": day,
            "acq": acquired,
            "instr": instrument,
            "conf": confidence,
            "pct": confidence_pct,
            "ver": "2.0NRT" if product == "NRT" else "2",
            "type": type_,
            "x": x,
            "y": y,
        },
    )
    return hotspot_id


def add_mask_cell(
    conn: psycopg.Connection[Any],
    cell_id: str,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
) -> None:
    conn.execute(
        "INSERT INTO ref.static_heat_source (cell_id, geom, reason) "
        "VALUES (%s, ST_MakeEnvelope(%s, %s, %s, %s, 9473), 'test')",
        (cell_id, xmin, ymin, xmax, ymax),
    )


def start_run(conn: psycopg.Connection[Any], day: date = DAY) -> runlog.Run:
    return runlog.start(conn, "manual", day, environ={})


def stored_counts(conn: psycopg.Connection[Any], run_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT counts FROM meta.run WHERE run_id = %s", (run_id,))
    found = row.fetchone()
    assert found is not None
    counts: dict[str, Any] = found[0]
    return counts


def mart_rows(
    conn: psycopg.Connection[Any],
    *,
    day: date = DAY,
    profile: str = "default",
    version_id: int | None = None,
) -> list[tuple[str, int, int, int]]:
    rows = conn.execute(
        "SELECT poa_code_2021, radius_m, buildings_exposed, hotspots "
        "FROM mart.exposure_daily WHERE utc_date = %s AND filter_profile = %s "
        "AND (%s::integer IS NULL OR building_version_id = %s) "
        "ORDER BY poa_code_2021, radius_m",
        (day, profile, version_id, version_id),
    ).fetchall()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def abs_rows(
    conn: psycopg.Connection[Any],
    day: date = DAY,
    profile: str = "default",
) -> list[tuple[str, int, int, int, float, float | None]]:
    rows = conn.execute(
        "SELECT poa_code_2021, radius_m, buildings_exposed, hotspots, "
        "abs_dwellings_exposed, osm_buildings_per_dwelling "
        "FROM mart.exposure_daily WHERE utc_date = %s AND filter_profile = %s "
        "ORDER BY poa_code_2021, radius_m",
        (day, profile),
    ).fetchall()
    return [(r[0], r[1], r[2], r[3], r[4], r[5]) for r in rows]


def current_rows(conn: psycopg.Connection[Any]) -> list[tuple[Any, ...]]:
    return conn.execute(
        "SELECT * FROM mart.exposure_current ORDER BY utc_date, poa_code_2021, radius_m"
    ).fetchall()


def mart_checksum(conn: psycopg.Connection[Any]) -> str:
    row = conn.execute(
        "SELECT md5("
        "coalesce((SELECT string_agg(d::text, '|' ORDER BY "
        f"{_PK_ORDER}) FROM mart.exposure_daily d), '') || "
        "coalesce((SELECT string_agg(c::text, '|' ORDER BY "
        "utc_date, filter_profile, building_version_id) "
        "FROM mart.exposure_computed c), ''))"
    ).fetchone()
    assert row is not None
    digest: str = row[0]
    return digest


@dataclass
class HandFixture:
    version_id: int
    hotspots: dict[str, str]


def seed_hand_fixture(conn: psycopg.Connection[Any]) -> HandFixture:
    """Six buildings and three hotspots with hand-computed exposure."""
    add_standard_mesh_blocks(conn)
    v = add_building_version(conn, date(2026, 11, 1))
    add_building(conn, v, 1, point(X0 + 500, Y0), MB_6001)
    add_building(conn, v, 2, square(X0 + 3000, Y0, 10), MB_6001)
    add_building(conn, v, 3, point(X0 + 12000, Y0), MB_6001)
    add_building(conn, v, 4, point(X0 + 20000, Y0 + 700), MB_6002)
    add_building(conn, v, 5, point(X0 + 20000, Y0 + 50000), MB_6002)
    add_building(conn, v, 6, point(X0, Y0 + 26000), MB_6003)
    mark_loaded(conn, v)
    hotspots = {
        "H1": add_hotspot(conn, "H1", X0, Y0),
        "H2": add_hotspot(conn, "H2", X0 + 20000, Y0),
        "H3": add_hotspot(conn, "H3", X0, Y0 + 30000),
    }
    return HandFixture(version_id=v, hotspots=hotspots)
