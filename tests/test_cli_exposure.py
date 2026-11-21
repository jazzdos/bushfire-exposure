"""Tests for the `exposure` command."""

import pytest
from typer.testing import CliRunner

import exposure_helpers as eh
from fire_exposure.cli import build_app
from fire_exposure.db import connect

UNASSIGNED_ZERO = {"1000": 0, "5000": 0, "10000": 0}


def run_count(dsn: str) -> int:
    with connect(dsn) as conn:
        row = conn.execute("SELECT count(*) FROM meta.run").fetchone()
    assert row is not None
    return int(row[0])


def test_help_lists_exposure() -> None:
    result = CliRunner().invoke(build_app(), ["--help"])
    assert result.exit_code == 0
    assert "exposure" in result.output


def test_missing_dsn_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(build_app(), ["exposure", "--date", "2026-01-15"])
    assert result.exit_code == 2
    assert "a database DSN is required" in result.output


@pytest.mark.db
def test_bad_date_exits_2(db_dsn: str) -> None:
    eh.migrated(db_dsn)
    result = CliRunner().invoke(
        build_app(), ["exposure", "--date", "2026-13-01", "--dsn", db_dsn]
    )
    assert result.exit_code == 2
    assert "invalid --date '2026-13-01'; use YYYY-MM-DD" in result.output
    assert run_count(db_dsn) == 0


@pytest.mark.db
def test_unknown_profile_exits_2(db_dsn: str) -> None:
    eh.migrated(db_dsn)
    result = CliRunner().invoke(
        build_app(),
        ["exposure", "--date", "2026-01-15", "--profile", "nope", "--dsn", db_dsn],
    )
    assert result.exit_code == 2
    assert "unknown profile 'nope'" in result.output
    assert run_count(db_dsn) == 0


@pytest.mark.db
def test_success_records_manual_run(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    fixture = eh.seed_hand_fixture(conn)
    result = CliRunner().invoke(
        build_app(), ["exposure", "--date", "2026-01-15", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == [
        f"exposure 2026-01-15 profile default building version "
        f"{fixture.version_id}: 8 rows",
        "unassigned buildings exposed: 1000 m 0, 5000 m 0, 10000 m 0",
    ]
    runs = conn.execute(
        "SELECT run_id, kind, status, partition_date FROM meta.run"
    ).fetchall()
    assert len(runs) == 1
    run_id, kind, status, partition = runs[0]
    assert (kind, status, partition) == ("manual", "succeeded", eh.DAY)
    counts = eh.stored_counts(conn, run_id)
    assert counts["unassigned_buildings_exposed"] == UNASSIGNED_ZERO
    assert len(eh.mart_rows(conn)) == 8


@pytest.mark.db
def test_unassigned_count_reaches_run_row(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    eh.add_standard_mesh_blocks(conn)
    version = eh.add_building_version(conn, eh.DAY)
    eh.add_building(conn, version, 1, eh.point(eh.X0 + 300, eh.Y0), None)
    eh.mark_loaded(conn, version)
    eh.add_hotspot(conn, "H1", eh.X0, eh.Y0)
    result = CliRunner().invoke(
        build_app(), ["exposure", "--date", "2026-01-15", "--dsn", db_dsn]
    )
    assert result.exit_code == 0, result.output
    assert (
        result.output.splitlines()[1]
        == "unassigned buildings exposed: 1000 m 1, 5000 m 1, 10000 m 1"
    )
    row = conn.execute("SELECT run_id FROM meta.run").fetchone()
    assert row is not None
    counts = eh.stored_counts(conn, row[0])
    assert counts["unassigned_buildings_exposed"] == {
        "1000": 1,
        "5000": 1,
        "10000": 1,
    }


@pytest.mark.db
def test_no_loaded_version_exits_1_and_fails_run(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    result = CliRunner().invoke(
        build_app(), ["exposure", "--date", "2026-01-15", "--dsn", db_dsn]
    )
    assert result.exit_code == 1
    assert "no loaded building version" in result.output
    runs = conn.execute("SELECT status, failed_step FROM meta.run").fetchall()
    assert runs == [("failed", "exposure")]
    row = conn.execute("SELECT count(*) FROM mart.exposure_daily").fetchone()
    assert row is not None and row[0] == 0
