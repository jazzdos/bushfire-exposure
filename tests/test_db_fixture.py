"""Tests for the per-test PostGIS database fixture in conftest.py."""

import math
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

from conftest import (
    EPSG_9473_PROJ4TEXT,
    EPSG_9473_SRTEXT,
    REGISTER_EPSG_9473_SQL,
    admin_dsn,
    fresh_database,
)


@pytest.mark.db
def test_postgis_and_srid_9473(db_dsn: str) -> None:
    with psycopg.connect(db_dsn) as conn:
        version = conn.execute("select postgis_full_version()").fetchone()
        assert version is not None
        assert isinstance(version[0], str)
        assert version[0]

        row = conn.execute(
            "select count(*), min(auth_name), min(auth_srid) "
            "from spatial_ref_sys where srid = 9473"
        ).fetchone()
        assert row == (1, "EPSG", 9473)

        xy = conn.execute(
            "select ST_X(p), ST_Y(p) from (select ST_Transform("
            "ST_SetSRID(ST_MakePoint(115.86, -31.95), 4326), 9473) as p) s"
        ).fetchone()
        assert xy is not None
        assert all(math.isfinite(v) for v in xy)


@pytest.mark.db
def test_register_is_idempotent(db_dsn: str) -> None:
    with psycopg.connect(db_dsn) as conn:
        conn.execute(REGISTER_EPSG_9473_SQL, (EPSG_9473_SRTEXT, EPSG_9473_PROJ4TEXT))
        row = conn.execute(
            "select count(*) from spatial_ref_sys where srid = 9473"
        ).fetchone()
        assert row == (1,)


def _scratch_roundtrip(dsn: str) -> None:
    with psycopg.connect(dsn) as conn:
        conn.execute("create table scratch (id int)")
        conn.execute("insert into scratch values (1)")
        assert conn.execute("select id from scratch").fetchall() == [(1,)]


@pytest.mark.db
def test_same_table_a(db_dsn: str) -> None:
    _scratch_roundtrip(db_dsn)


@pytest.mark.db
def test_same_table_b(db_dsn: str) -> None:
    _scratch_roundtrip(db_dsn)


def _database_names() -> set[str]:
    with psycopg.connect(admin_dsn(), autocommit=True) as conn:
        return {r[0] for r in conn.execute("select datname from pg_database")}


@pytest.mark.db
def test_database_name_and_cleanup() -> None:
    with fresh_database(admin_dsn()) as dsn:
        with psycopg.connect(dsn) as conn:
            row = conn.execute("select current_database()").fetchone()
        assert row is not None
        name = row[0]
        assert re.fullmatch(r"t_[0-9a-f]{32}", name)
        assert name in _database_names()
    assert name not in _database_names()


@pytest.mark.db
def test_database_dropped_when_body_raises() -> None:
    seen: list[str] = []
    with pytest.raises(RuntimeError, match="boom"):
        with fresh_database(admin_dsn()) as dsn:
            with psycopg.connect(dsn) as conn:
                row = conn.execute("select current_database()").fetchone()
            assert row is not None
            seen.append(row[0])
            raise RuntimeError("boom")
    assert len(seen) == 1
    assert seen[0] not in _database_names()


def test_unreachable_server_fails_naming_db_up() -> None:
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            "-m",
            "db",
            "-p",
            "no:cacheprovider",
            "tests/test_db_fixture.py",
        ],
        cwd=Path(__file__).parents[1],
        env={
            **os.environ,
            "FIRE_EXPOSURE_TEST_DSN": "postgresql://postgres@127.0.0.1:1/postgres",
        },
        capture_output=True,
        text=True,
        timeout=120,
    )
    output = proc.stdout + proc.stderr
    assert proc.returncode != 0
    assert "scripts/db-up" in output
    assert "failed" in output
    assert "skipped" not in output
