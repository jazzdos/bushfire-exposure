"""Tests that meta.fetch_log and meta.verify refuse UPDATE, DELETE and TRUNCATE."""

import uuid
from collections.abc import Iterator
from datetime import date, timedelta
from typing import Any

import psycopg
import pytest

from fire_exposure.db import connect, migrate

TABLES = ("meta.fetch_log", "meta.verify")


@pytest.fixture
def conn(db_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    c = connect(db_dsn)
    try:
        migrate(c)
        yield c
    finally:
        c.close()


def _insert_row(conn: psycopg.Connection[Any], table: str) -> None:
    if table == "meta.fetch_log":
        conn.execute(
            "INSERT INTO meta.fetch_log "
            "(dataset, as_of, url_redacted, path, sha256, bytes) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            ("firms_x", "20261120T030405Z", "u", "p", "a" * 64, 1),
        )
        return
    run_id = uuid.uuid4()
    conn.execute("INSERT INTO meta.run (run_id, kind) VALUES (%s, 'verify')", (run_id,))
    start = date(2026, 11, 9)
    conn.execute(
        "INSERT INTO meta.verify "
        "(run_id, window_start, window_end, sensor, outcome) "
        "VALUES (%s, %s, %s, %s, 'missed')",
        (run_id, start, start + timedelta(days=7), "VIIRS_NOAA20"),
    )


def _count(conn: psycopg.Connection[Any], table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    assert row is not None
    return int(row[0])


def _snapshot(conn: psycopg.Connection[Any], table: str) -> list[tuple[Any, ...]]:
    return conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()  # noqa: S608


@pytest.mark.db
@pytest.mark.parametrize("table", TABLES)
def test_insert_is_allowed(conn: psycopg.Connection[Any], table: str) -> None:
    _insert_row(conn, table)
    assert _count(conn, table) == 1


@pytest.mark.db
@pytest.mark.parametrize("table", TABLES)
@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE {table} SET run_id = run_id",
        "DELETE FROM {table}",
        "TRUNCATE {table}",
    ],
    ids=["update", "delete", "truncate"],
)
def test_change_is_refused_and_row_kept(
    conn: psycopg.Connection[Any], table: str, statement: str
) -> None:
    _insert_row(conn, table)
    before = _snapshot(conn, table)
    with pytest.raises(psycopg.errors.RaiseException, match=f"{table} is append only"):
        conn.execute(statement.format(table=table))
    assert _count(conn, table) == 1
    assert _snapshot(conn, table) == before
