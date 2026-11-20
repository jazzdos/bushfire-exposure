"""Tests for the forward-only SQL migration runner."""

import hashlib
import math
import subprocess
import zipfile
from pathlib import Path

import psycopg
import pytest

from conftest import EPSG_9473_PROJ4TEXT, EPSG_9473_SRTEXT
from fire_exposure.db import (
    DEFAULT_MIGRATIONS_DIR,
    MigrationChecksumError,
    connect,
    discover_migrations,
    migrate,
)

SHIPPED_0001 = (
    Path(__file__).parent.parent
    / "src"
    / "fire_exposure"
    / "sql"
    / "migrations"
    / "0001_base.sql"
)

SHIPPED_VERSIONS = [
    version for version, _, _ in discover_migrations(DEFAULT_MIGRATIONS_DIR)
]
assert SHIPPED_VERSIONS[0] == 1


def write_migrations(directory: Path, files: dict[str, str]) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (directory / name).write_bytes(text.encode())
    return directory


def recorded_versions(dsn: str) -> list[int]:
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT version FROM meta.schema_migrations ORDER BY version"
        ).fetchall()
    return [row[0] for row in rows]


def test_stray_sql_filename_is_rejected(tmp_path: Path) -> None:
    write_migrations(tmp_path, {"0001_a.sql": "SELECT 1;", "bad-name.sql": "SELECT 1;"})
    with pytest.raises(ValueError, match="bad-name.sql"):
        discover_migrations(tmp_path)


def test_duplicate_version_is_rejected(tmp_path: Path) -> None:
    write_migrations(tmp_path, {"0001_a.sql": "SELECT 1;", "0001_b.sql": "SELECT 1;"})
    with pytest.raises(ValueError, match="0001"):
        discover_migrations(tmp_path)


@pytest.mark.db
def test_empty_db_creates_schemas_and_records_0001(db_dsn: str) -> None:
    with psycopg.connect(db_dsn, autocommit=True) as other:
        other.execute("DELETE FROM spatial_ref_sys WHERE srid = 9473")

    conn = connect(db_dsn)
    try:
        assert migrate(conn) == SHIPPED_VERSIONS
    finally:
        conn.close()

    with psycopg.connect(db_dsn) as check:
        schemas = {
            row[0]
            for row in check.execute(
                "SELECT schema_name FROM information_schema.schemata"
            ).fetchall()
        }
        assert {"meta", "core", "ref", "mart"} <= schemas

        rows = check.execute(
            "SELECT version, name, sha256 FROM meta.schema_migrations WHERE version = 1"
        ).fetchall()
        digest = hashlib.sha256(SHIPPED_0001.read_bytes()).hexdigest()
        assert rows == [(1, "base", digest)]

        srs = check.execute(
            "SELECT auth_name, auth_srid, srtext, proj4text "
            "FROM spatial_ref_sys WHERE srid = 9473"
        ).fetchall()
        assert srs == [("EPSG", 9473, EPSG_9473_SRTEXT, EPSG_9473_PROJ4TEXT)]

        xy = check.execute(
            "SELECT ST_X(p), ST_Y(p) FROM (SELECT ST_Transform("
            "ST_SetSRID(ST_MakePoint(115.86, -31.95), 4326), 9473) AS p) s"
        ).fetchone()
        assert xy is not None
        assert all(math.isfinite(value) for value in xy)


@pytest.mark.db
def test_second_migrate_applies_nothing(db_dsn: str) -> None:
    conn = connect(db_dsn)
    try:
        assert migrate(conn) == SHIPPED_VERSIONS
        before = conn.execute(
            "SELECT * FROM meta.schema_migrations ORDER BY version"
        ).fetchall()
        assert migrate(conn) == []
        after = conn.execute(
            "SELECT * FROM meta.schema_migrations ORDER BY version"
        ).fetchall()
    finally:
        conn.close()
    assert before == after


@pytest.mark.db
def test_changed_bytes_raise_checksum_error(db_dsn: str, tmp_path: Path) -> None:
    directory = write_migrations(
        tmp_path,
        {
            "0001_a.sql": "CREATE SCHEMA s_a;",
            "0002_b.sql": "CREATE SCHEMA s_b;",
        },
    )
    conn = connect(db_dsn)
    try:
        assert migrate(conn, directory) == [1, 2]
        write_migrations(
            tmp_path,
            {
                "0001_a.sql": "CREATE SCHEMA s_a; -- edited",
                "0003_c.sql": "CREATE SCHEMA s_c;",
            },
        )
        with pytest.raises(MigrationChecksumError, match="0001_a.sql"):
            migrate(conn, directory)
        assert conn.execute("SELECT to_regnamespace('s_c')").fetchone() == (None,)
    finally:
        conn.close()
    assert recorded_versions(db_dsn) == [1, 2]


@pytest.mark.db
def test_non_autocommit_connection_is_rejected(db_dsn: str) -> None:
    with psycopg.connect(db_dsn) as conn:
        with pytest.raises(RuntimeError, match="autocommit"):
            migrate(conn)
    with psycopg.connect(db_dsn, autocommit=True) as other:
        assert other.execute(
            "SELECT to_regclass('meta.schema_migrations')"
        ).fetchone() == (None,)


@pytest.mark.db
def test_failing_migration_leaves_nothing(db_dsn: str, tmp_path: Path) -> None:
    directory = write_migrations(
        tmp_path,
        {
            "0001_a.sql": "CREATE SCHEMA s_a;",
            "0002_b.sql": "CREATE TABLE public.partial_t (id int); SELECT 1/0;",
        },
    )
    conn = connect(db_dsn)
    try:
        with pytest.raises(psycopg.errors.DivisionByZero):
            migrate(conn, directory)
        assert conn.execute("SELECT to_regclass('public.partial_t')").fetchone() == (
            None,
        )
    finally:
        conn.close()
    assert recorded_versions(db_dsn) == [1]


@pytest.mark.db
def test_out_of_order_migration_is_applied(db_dsn: str, tmp_path: Path) -> None:
    directory = write_migrations(
        tmp_path,
        {
            "0001_a.sql": "CREATE SCHEMA s_a;",
            "0301_c.sql": "CREATE SCHEMA s_c;",
        },
    )
    conn = connect(db_dsn)
    try:
        assert migrate(conn, directory) == [1, 301]
        write_migrations(tmp_path, {"0201_b.sql": "CREATE SCHEMA s_b;"})
        assert migrate(conn, directory) == [201]
        assert conn.execute(
            "SELECT 1 FROM information_schema.schemata WHERE schema_name = 's_b'"
        ).fetchone() == (1,)
    finally:
        conn.close()
    assert recorded_versions(db_dsn) == [1, 201, 301]


def test_wheel_contains_migration(tmp_path: Path) -> None:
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
        assert "fire_exposure/sql/migrations/0001_base.sql" in archive.namelist()
