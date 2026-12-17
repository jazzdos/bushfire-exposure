"""Shared fixtures: a fresh, disposable PostGIS database per test."""

import os
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

# typer 0.29 forces Rich terminal output when GITHUB_ACTIONS is set and reads
# this variable at import, so --help text would carry ANSI styling and split
# plain option names. It must be set before typer is imported.
os.environ.setdefault("_TYPER_FORCE_DISABLE_TERMINAL", "1")

DEFAULT_DSN = "postgresql://postgres@127.0.0.1:55432/postgres"

# The stock postgis image has no spatial_ref_sys row for SRID 9473 (GDA2020 /
# Australian Albers), so every fresh database registers it. The S04
# 0001_base.sql migration cannot import these Python constants; it copies the
# same literals into its own INSERT. Generated from PROJ.
EPSG_9473_SRTEXT = (
    'PROJCS["GDA2020 / Australian Albers",GEOGCS["GDA2020",'
    'DATUM["Geocentric_Datum_of_Australia_2020",'
    'SPHEROID["GRS 1980",6378137,298.257222101,AUTHORITY["EPSG","7019"]],'
    'AUTHORITY["EPSG","1168"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],'
    'UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],'
    'AUTHORITY["EPSG","7844"]],PROJECTION["Albers_Conic_Equal_Area"],'
    'PARAMETER["latitude_of_center",0],PARAMETER["longitude_of_center",132],'
    'PARAMETER["standard_parallel_1",-18],PARAMETER["standard_parallel_2",-36],'
    'PARAMETER["false_easting",0],PARAMETER["false_northing",0],'
    'UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],'
    'AXIS["Northing",NORTH],AUTHORITY["EPSG","9473"]]'
)
EPSG_9473_PROJ4TEXT = (
    "+proj=aea +lat_0=0 +lon_0=132 +lat_1=-18 +lat_2=-36 +x_0=0 +y_0=0 "
    "+ellps=GRS80 +units=m +no_defs"
)
REGISTER_EPSG_9473_SQL = (
    "INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text) "
    "VALUES (9473, 'EPSG', 9473, %s, %s) ON CONFLICT (srid) DO NOTHING"
)


def admin_dsn() -> str:
    """DSN of the server that hosts the per-test databases."""
    return os.environ.get("FIRE_EXPOSURE_TEST_DSN", DEFAULT_DSN)


@contextmanager
def fresh_database(admin: str) -> Iterator[str]:
    """Create a fresh PostGIS database on `admin`, yield its DSN, always drop it."""
    try:
        admin_conn = psycopg.connect(admin, autocommit=True, connect_timeout=3)
    except psycopg.OperationalError:
        info = conninfo_to_dict(admin)
        host = info.get("host") or "127.0.0.1"
        port = info.get("port") or "55432"
        pytest.fail(
            f"PostGIS test database unreachable at {host}:{port}; "
            "run scripts/db-up first",
            pytrace=False,
        )
    name = f"t_{uuid.uuid4().hex}"
    try:
        admin_conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        test_dsn = make_conninfo(admin, dbname=name)
        with psycopg.connect(test_dsn, autocommit=True) as conn:
            conn.execute("CREATE EXTENSION IF NOT EXISTS postgis")
            conn.execute(
                REGISTER_EPSG_9473_SQL, (EPSG_9473_SRTEXT, EPSG_9473_PROJ4TEXT)
            )
        yield test_dsn
    finally:
        try:
            admin_conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(name)
                )
            )
        finally:
            admin_conn.close()


@pytest.fixture
def db_dsn() -> Iterator[str]:
    """Yield the DSN of a fresh PostGIS database that is dropped afterwards."""
    with fresh_database(admin_dsn()) as dsn:
        yield dsn


@pytest.fixture(autouse=True)
def _require_db(request: pytest.FixtureRequest) -> None:
    """Give every db-marked test a fresh database or the unreachable failure."""
    if request.node.get_closest_marker("db") is not None:
        request.getfixturevalue("db_dsn")
