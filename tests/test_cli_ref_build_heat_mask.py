"""Tests for the `ref build-heat-mask` command."""

from datetime import date

import psycopg.conninfo
import pytest
from typer.testing import CliRunner

import exposure_helpers as eh
from fire_exposure.cli import build_app
from fire_exposure.db import connect
from fire_exposure.heat_mask import mask_checksum

COMMAND = ["ref", "build-heat-mask"]


def seed_one_cell(dsn: str) -> None:
    """20 distinct days over 4 months in one 1 km cell."""
    conn = eh.migrated(dsn)
    try:
        for m in range(1, 5):
            for d in range(1, 6):
                day = date(2026, m, d)
                eh.add_hotspot(conn, f"cli-{day}", eh.X0 + 500, eh.Y0 + 500, day=day)
    finally:
        conn.close()


def run(dsn: str) -> tuple[int, list[str]]:
    result = CliRunner().invoke(build_app(), [*COMMAND, "--dsn", dsn])
    return result.exit_code, result.output.splitlines()


def test_help_lists_build_heat_mask() -> None:
    result = CliRunner().invoke(build_app(), ["ref", "--help"])
    assert result.exit_code == 0
    assert "build-heat-mask" in result.output


def test_missing_dsn_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(build_app(), COMMAND)
    assert result.exit_code == 2
    assert "a database DSN is required" in result.output + result.stderr


@pytest.mark.db
def test_success_builds_and_records_manual_run(db_dsn: str) -> None:
    seed_one_cell(db_dsn)
    code, lines = run(db_dsn)
    assert code == 0, lines
    with connect(db_dsn) as conn:
        checksum, cells = mask_checksum(conn)
        runs = conn.execute("SELECT kind, status, counts FROM meta.run").fetchall()
    assert cells == 1
    assert lines == [
        "static heat source: 1 cells (min_days 16, min_months 3)",
        f"checksum: {checksum}",
    ]
    assert len(runs) == 1
    kind, status, counts = runs[0]
    assert (kind, status) == ("manual", "succeeded")
    assert counts["static_heat_source"]["cells"] == 1


@pytest.mark.db
def test_repeat_run_prints_same_checksum(db_dsn: str) -> None:
    seed_one_cell(db_dsn)
    first = run(db_dsn)
    second = run(db_dsn)
    assert first[0] == second[0] == 0
    assert first[1][1] == second[1][1]


@pytest.mark.db
def test_unreachable_database_exits_1_without_password(db_dsn: str) -> None:
    bad = psycopg.conninfo.make_conninfo(db_dsn, dbname="nonexistent_db_x")
    result = CliRunner().invoke(build_app(), [*COMMAND, "--dsn", bad])
    assert result.exit_code == 1
    password = psycopg.conninfo.conninfo_to_dict(db_dsn).get("password")
    if password:
        assert password not in result.output + result.stderr
