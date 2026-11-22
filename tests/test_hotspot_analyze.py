"""Tests that the hotspot loader analyzes core.hotspot after each slice commits."""

import logging
from collections.abc import Callable
from datetime import date
from typing import Any, Final

import psycopg
import pytest
from psycopg.pq import TransactionStatus

import exposure_helpers as eh
from exposure_plan_helpers import SENSOR, make_rows, meta
from fire_exposure.load.hotspots import replace_slice

NEW_DAY: Final = date(2026, 1, 10)

type Recorded = list[tuple[str, TransactionStatus]]


def record_analyze(
    conn: psycopg.Connection[Any],
    *,
    raises: Callable[[], Exception] | None = None,
) -> Recorded:
    """Wrap conn.execute to record ANALYZE core.hotspot statements."""
    recorded: Recorded = []
    original = conn.execute

    def execute(query: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(query, str) and query.startswith("ANALYZE core.hotspot"):
            recorded.append((query, conn.info.transaction_status))
            if raises is not None:
                raise raises()
        return original(query, *args, **kwargs)

    conn.execute = execute  # type: ignore[method-assign,assignment]  # test spy
    return recorded


def count_hotspot_stats(conn: psycopg.Connection[Any]) -> int:
    row = conn.execute(
        "SELECT count(*) FROM pg_stats WHERE schemaname = 'core' "
        "AND tablename = 'hotspot'"
    ).fetchone()
    assert row is not None
    count: int = row[0]
    return count


@pytest.mark.db
def test_analyze_runs_after_the_slice_commits(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    # Autovacuum must not create the statistics the assertion looks for.
    conn.execute("ALTER TABLE core.hotspot SET (autovacuum_enabled = false)")
    recorded = record_analyze(conn)
    rows = make_rows(conn, NEW_DAY, 50, 0.0)
    replace_slice(conn, SENSOR, NEW_DAY, meta("small"), rows)
    assert len(recorded) == 1
    assert recorded[0][1] == TransactionStatus.IDLE
    assert count_hotspot_stats(conn) > 0


@pytest.mark.db
def test_analyze_runs_for_unchanged_and_empty_slices(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    recorded = record_analyze(conn)
    rows = make_rows(conn, NEW_DAY, 20, 0.0)
    created = replace_slice(conn, SENSOR, NEW_DAY, meta("body"), rows)
    assert created.action == "created"
    assert len(recorded) == 1
    again = replace_slice(conn, SENSOR, NEW_DAY, meta("body"), rows)
    assert again.action == "unchanged"
    assert len(recorded) == 2
    emptied = replace_slice(conn, SENSOR, NEW_DAY, meta("empty"), [], allow_empty=True)
    assert emptied.row_count == 0
    assert len(recorded) == 3


@pytest.mark.db
def test_analyze_failure_is_logged_not_raised(
    db_dsn: str, caplog: pytest.LogCaptureFixture
) -> None:
    conn = eh.migrated(db_dsn)
    recorded = record_analyze(
        conn, raises=lambda: psycopg.errors.InsufficientPrivilege("denied")
    )
    rows = make_rows(conn, NEW_DAY, 20, 0.0)
    with caplog.at_level(logging.WARNING, logger="fire_exposure.load.hotspots"):
        result = replace_slice(conn, SENSOR, NEW_DAY, meta("denied"), rows)
    assert len(recorded) == 1
    assert result.row_count == 20
    with psycopg.connect(db_dsn) as other:
        slices = other.execute(
            "SELECT row_count FROM core.hotspot_slice WHERE utc_date = %s", (NEW_DAY,)
        ).fetchall()
        hotspot_count = other.execute("SELECT count(*) FROM core.hotspot").fetchone()
    assert slices == [(20,)]
    assert hotspot_count == (20,)
    assert any(
        record.name == "fire_exposure.load.hotspots"
        and record.levelno == logging.WARNING
        and "ANALYZE" in record.getMessage()
        for record in caplog.records
    )
