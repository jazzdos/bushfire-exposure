"""Tests for the append-only exposure history and its views."""

import hashlib
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import pytest

import exposure_helpers as eh
from fire_exposure import exposure, runlog
from fire_exposure.exposure import compute_exposure

DAY = eh.DAY
EMPTY_SHA = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
KEY = "utc_date, filter_profile, building_version_id"
HISTORY_ORDER = f"{KEY}, version_no, poa_code_2021, radius_m"


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def _history(
    conn: psycopg.Connection[Any], table: str = "mart.exposure_history"
) -> list[tuple[Any, ...]]:
    return conn.execute(f"SELECT * FROM {table} ORDER BY {HISTORY_ORDER}").fetchall()  # noqa: S608


def _versions(conn: psycopg.Connection[Any]) -> list[tuple[Any, ...]]:
    return conn.execute(
        f"SELECT * FROM mart.exposure_history_version ORDER BY {KEY}, version_no"  # noqa: S608
    ).fetchall()


def _count(conn: psycopg.Connection[Any], table: str) -> int:
    row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608
    assert row is not None
    return int(row[0])


def _change_to_sp(conn: psycopg.Connection[Any], fixture: eh.HandFixture) -> None:
    """Replace the NRT slice with SP data that moves one hotspot."""
    conn.execute(
        "DELETE FROM core.hotspot WHERE hotspot_id = %s", (fixture.hotspots["H2"],)
    )
    conn.execute(
        "UPDATE core.hotspot_slice SET product = 'SP', source = 'VIIRS_NOAA20_SP' "
        "WHERE sensor = 'VIIRS_NOAA20'"
    )
    eh.add_hotspot(
        conn,
        "H4",
        eh.X0 + 500,
        eh.Y0,
        product="SP",
        sensor="VIIRS_NOAA20",
    )


@pytest.mark.db
def test_two_identical_runs_leave_one_version(conn: psycopg.Connection[Any]) -> None:
    eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    first = compute_exposure(conn, run, DAY)
    second = compute_exposure(conn, run, DAY)
    assert first.history_version_no == 1
    assert second.history_version_no is None
    rows = _history(conn)
    assert len(rows) == 8
    assert {r[_col(conn, "version_no")] for r in rows} == {1}
    assert _count(conn, "mart.exposure_history_version") == 1


def _col(conn: psycopg.Connection[Any], name: str) -> int:
    """Return the zero-based position of a mart.exposure_history column."""
    cols = [
        r[0]
        for r in conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'mart' AND table_name = 'exposure_history' "
            "ORDER BY ordinal_position"
        ).fetchall()
    ]
    return cols.index(name)


@pytest.mark.db
def test_nrt_to_sp_replacement_adds_second_version(
    conn: psycopg.Connection[Any],
) -> None:
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    snapshot = _history(conn)
    _change_to_sp(conn, fixture)
    result = compute_exposure(conn, run, DAY)
    assert result.history_version_no == 2
    versions = _versions(conn)
    assert [v[3] for v in versions] == [1, 2]
    assert versions[0][6] != versions[1][6]
    version_col = _col(conn, "version_no")
    rows = _history(conn)
    assert [r for r in rows if r[version_col] == 1] == snapshot
    assert any(r[version_col] == 2 for r in rows)


@pytest.mark.db
def test_update_delete_truncate_raise_as_superuser(
    conn: psycopg.Connection[Any],
) -> None:
    row = conn.execute(
        "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    assert row == (True,)
    eh.seed_hand_fixture(conn)
    compute_exposure(conn, eh.start_run(conn), DAY)
    for table, column in (
        ("mart.exposure_history", "buildings_exposed"),
        ("mart.exposure_history_version", "row_count"),
    ):
        before = _count(conn, table)
        assert before > 0
        statements = (
            f"UPDATE {table} SET {column} = {column} + 1",
            f"DELETE FROM {table}",
            f"TRUNCATE {table} CASCADE",
        )
        for statement in statements:
            with pytest.raises(psycopg.errors.RaiseException):
                conn.execute(statement)  # type: ignore[call-overload]
            assert _count(conn, table) == before


@pytest.mark.db
def test_second_building_version_adds_its_own_history(
    conn: psycopg.Connection[Any],
) -> None:
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, building_version_id=fixture.version_id)
    first_snapshot = _history(conn)
    v2 = eh.add_building_version(conn, date(2026, 11, 2))
    eh.add_building(conn, v2, 1, eh.point(eh.X0 + 500, eh.Y0), eh.MB_6001)
    eh.mark_loaded(conn, v2)
    compute_exposure(conn, run, DAY, building_version_id=v2)
    versions = _versions(conn)
    assert sorted((v[2], v[3]) for v in versions) == [
        (fixture.version_id, 1),
        (v2, 1),
    ]
    bv = _col(conn, "building_version_id")
    rows = _history(conn)
    assert [r for r in rows if r[bv] == fixture.version_id] == first_snapshot
    assert any(r[bv] == v2 for r in rows)


@pytest.mark.db
def test_first_reported_and_latest_views(conn: psycopg.Connection[Any]) -> None:
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    version_col = _col(conn, "version_no")
    only_one = _history(conn)
    assert _history(conn, "mart.exposure_first_reported") == only_one
    assert _history(conn, "mart.exposure_latest") == only_one
    _change_to_sp(conn, fixture)
    compute_exposure(conn, run, DAY)
    rows = _history(conn)
    first = _history(conn, "mart.exposure_first_reported")
    latest = _history(conn, "mart.exposure_latest")
    assert first == [r for r in rows if r[version_col] == 1]
    assert latest == [r for r in rows if r[version_col] == 2]
    assert first and latest


@pytest.mark.db
def test_hash_matches_independent_computation(conn: psycopg.Connection[Any]) -> None:
    eh.seed_hand_fixture(conn)
    compute_exposure(conn, eh.start_run(conn), DAY)
    mart = conn.execute(
        "SELECT poa_code_2021, radius_m, buildings_exposed, hotspots, "
        "abs_dwellings_exposed, osm_buildings_per_dwelling "
        "FROM mart.exposure_daily ORDER BY poa_code_2021, radius_m"
    ).fetchall()
    parts = []
    for poa, radius, n, h, dwellings, ratio in mart:
        # Mirrors the Postgres record text form for these column types.
        parts.append(
            f"({poa},{radius},{n},{h},{_pg_float(dwellings)},"
            f"{'' if ratio is None else _pg_float(ratio)})"
        )
    expected = hashlib.sha256("|".join(parts).encode()).hexdigest()
    rows = _history(conn)
    assert {r[_col(conn, "content_sha256")] for r in rows} == {expected}
    version = _versions(conn)[0]
    assert version[6] == expected
    assert version[7] == len(mart)


def _pg_float(value: float) -> str:
    """Format a float as Postgres prints it with extra_float_digits 1 or more."""
    text = repr(value)
    return text[:-2] if text.endswith(".0") else text


@pytest.mark.db
def test_history_carries_run_id_and_computed_at(
    conn: psycopg.Connection[Any],
) -> None:
    eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    before = eh.mart_checksum(conn)
    rows = conn.execute(
        "SELECT run_id::text, computed_at FROM mart.exposure_history"
    ).fetchall()
    assert len(rows) == 8
    assert {r[0] for r in rows} == {run.run_id}
    assert all(r[1] is not None for r in rows)
    header = conn.execute(
        "SELECT run_id::text, computed_at FROM mart.exposure_history_version"
    ).fetchall()
    assert len(header) == 1
    assert header[0][0] == run.run_id
    assert header[0][1] == rows[0][1]
    compute_exposure(conn, run, DAY)
    assert eh.mart_checksum(conn) == before


@pytest.mark.db
def test_empty_result_records_a_version_with_no_rows(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(eh.X0 + 500, eh.Y0), eh.MB_6001)
    eh.mark_loaded(conn, v)
    run = eh.start_run(conn)
    result = compute_exposure(conn, run, DAY)
    assert result.rows_written == 0
    assert result.history_version_no == 1
    versions = _versions(conn)
    assert len(versions) == 1
    assert versions[0][3] == 1
    assert versions[0][6] == EMPTY_SHA
    assert versions[0][7] == 0
    assert _count(conn, "mart.exposure_history") == 0
    again = compute_exposure(conn, run, DAY)
    assert again.history_version_no is None
    assert _count(conn, "mart.exposure_history_version") == 1


@pytest.mark.db
def test_recompute_to_empty_hides_stale_rows_in_latest(
    conn: psycopg.Connection[Any],
) -> None:
    eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    conn.execute("DELETE FROM core.hotspot WHERE utc_date = %s", (DAY,))
    result = compute_exposure(conn, run, DAY)
    assert result.history_version_no == 2
    versions = _versions(conn)
    assert [(v[3], v[7]) for v in versions] == [(1, 8), (2, 0)]
    assert _history(conn, "mart.exposure_latest") == []
    first = _history(conn, "mart.exposure_first_reported")
    assert len(first) == 8
    assert {r[_col(conn, "version_no")] for r in first} == {1}


@pytest.mark.db
def test_failure_rolls_back_history(conn: psycopg.Connection[Any]) -> None:
    eh.seed_hand_fixture(conn)
    bogus = runlog.Run(run_id=str(uuid.uuid4()))
    with pytest.raises(LookupError):
        compute_exposure(conn, bogus, DAY)
    assert _count(conn, "mart.exposure_history") == 0
    assert _count(conn, "mart.exposure_history_version") == 0


@pytest.mark.db
def test_history_append_failure_rolls_back_the_whole_compute(
    conn: psycopg.Connection[Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after append_history must undo the mart and history writes."""
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    history_before = _history(conn)
    versions_before = _versions(conn)
    checksum_before = eh.mart_checksum(conn)
    assert [v[3] for v in versions_before] == [1]

    _change_to_sp(conn, fixture)
    real_append = exposure.append_history

    def append_then_fail(*args: Any, **kwargs: Any) -> int | None:
        appended = real_append(*args, **kwargs)
        assert appended == 2
        raise RuntimeError("boom after append")

    monkeypatch.setattr(exposure, "append_history", append_then_fail)
    with pytest.raises(RuntimeError, match="boom after append"):
        compute_exposure(conn, run, DAY)

    assert _history(conn) == history_before
    assert _versions(conn) == versions_before
    assert eh.mart_checksum(conn) == checksum_before


def test_walkthrough_has_required_headings_in_order() -> None:
    path = (
        Path(__file__).resolve().parents[1] / "docs" / "walkthroughs" / "18-history.md"
    )
    text = path.read_text(encoding="utf-8")
    assert "—" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    wanted = [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
    for heading in wanted:
        assert headings.count(heading) == 1
    positions = [headings.index(heading) for heading in wanted]
    assert positions == sorted(positions)
