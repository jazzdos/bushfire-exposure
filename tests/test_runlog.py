"""Tests for the meta.run run log."""

import hashlib
import re
import uuid
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import pytest

from fire_exposure import runlog
from fire_exposure.db import connect, migrate
from fire_exposure.runlog import Run

REPO_ROOT = Path(__file__).resolve().parents[1]
DAY = date(2026, 1, 15)


def fetch_run(conn: psycopg.Connection[Any], run_id: str) -> dict[str, Any]:
    """Return the meta.run row for `run_id` as a dict."""
    cur = conn.execute("SELECT * FROM meta.run WHERE run_id = %s", (run_id,))
    columns = [d.name for d in cur.description or []]
    row = cur.fetchone()
    assert row is not None
    return dict(zip(columns, row, strict=True))


def insert_row(conn: psycopg.Connection[Any], *, status: str, age: str) -> uuid.UUID:
    """Insert a meta.run row with a given status and age (an interval string)."""
    run_id = uuid.uuid4()
    conn.execute(
        "INSERT INTO meta.run (run_id, kind, status, started_at) "
        "VALUES (%s, 'daily', %s, now() - %s::interval)",
        (run_id, status, age),
    )
    return run_id


# Pure unit tests of the helpers.


def test_git_sha_env_wins() -> None:
    assert runlog.git_sha({"FIRE_EXPOSURE_GIT_SHA": "abc123"}) == "abc123"


def test_git_sha_falls_back_to_git() -> None:
    sha = runlog.git_sha({})
    assert sha is not None
    assert re.fullmatch(r"[0-9a-f]{40}", sha)


def test_git_sha_empty_env_falls_back_to_git() -> None:
    sha = runlog.git_sha({"FIRE_EXPOSURE_GIT_SHA": ""})
    assert sha is not None
    assert re.fullmatch(r"[0-9a-f]{40}", sha)


def test_git_sha_none_when_git_fails(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*args: Any, **kwargs: Any) -> Any:
        raise FileNotFoundError("git")

    monkeypatch.setattr(runlog.subprocess, "run", boom)
    assert runlog.git_sha({}) is None


def test_uv_lock_sha256_env_wins() -> None:
    assert runlog.uv_lock_sha256({"FIRE_EXPOSURE_UV_LOCK_SHA256": "f00"}) == "f00"


def test_uv_lock_sha256_from_file() -> None:
    expected = hashlib.sha256((REPO_ROOT / "uv.lock").read_bytes()).hexdigest()
    assert runlog.uv_lock_sha256({}) == expected


def test_uv_lock_sha256_none_when_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runlog, "REPO_ROOT", Path("/nonexistent-dir"))
    assert runlog.uv_lock_sha256({}) is None


# Step recording (no db).


def test_step_records_failing_step_and_reraises_same_exception() -> None:
    run = Run(run_id="x")
    error = ValueError("boom")
    with pytest.raises(ValueError) as caught:
        with runlog.step(run, "fetch"):
            raise error
    assert caught.value is error
    assert run.failed_step == "fetch"


def test_nested_step_keeps_innermost_name() -> None:
    run = Run(run_id="x")
    with pytest.raises(RuntimeError):
        with runlog.step(run, "outer"):
            with runlog.step(run, "inner"):
                raise RuntimeError("boom")
    assert run.failed_step == "inner"


def test_clean_step_leaves_failed_step_none() -> None:
    run = Run(run_id="x")
    with runlog.step(run, "fetch"):
        pass
    assert run.failed_step is None


# Database tests.


@pytest.mark.db
def test_table_exists_and_checks_reject_bad_values(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO meta.run (run_id, kind) VALUES (%s, 'nightly')",
            (uuid.uuid4(),),
        )
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO meta.run (run_id, kind, status) "
            "VALUES (%s, 'daily', 'paused')",
            (uuid.uuid4(),),
        )
    conn.close()


@pytest.mark.db
def test_start_writes_running_row_with_server_versions(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "daily", DAY, environ={})
    row = fetch_run(conn, run.run_id)
    full = conn.execute("SELECT postgis_full_version()").fetchone()
    proj = conn.execute("SELECT postgis_proj_version()").fetchone()
    assert full is not None and proj is not None
    assert row["status"] == "running"
    assert row["kind"] == "daily"
    assert row["partition_date"] == DAY
    assert row["finished_at"] is None
    assert row["counts"] == {}
    assert row["postgis_version"] == full[0]
    assert row["proj_version"] == proj[0]
    assert run.counts == {}
    assert run.failed_step is None
    uuid.UUID(run.run_id)
    conn.close()


@pytest.mark.db
def test_start_records_env_values(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(
        conn,
        "manual",
        None,
        environ={
            "FIRE_EXPOSURE_GIT_SHA": "deadbeef",
            "FIRE_EXPOSURE_UV_LOCK_SHA256": "cafef00d",
        },
    )
    row = fetch_run(conn, run.run_id)
    assert row["git_sha"] == "deadbeef"
    assert row["uv_lock_sha256"] == "cafef00d"
    assert row["partition_date"] is None
    conn.close()


@pytest.mark.db
def test_start_records_git_and_lock_when_env_unset(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "verify", None, environ={})
    row = fetch_run(conn, run.run_id)
    assert re.fullmatch(r"[0-9a-f]{40}", row["git_sha"])
    expected = hashlib.sha256((REPO_ROOT / "uv.lock").read_bytes()).hexdigest()
    assert row["uv_lock_sha256"] == expected
    conn.close()


@pytest.mark.db
def test_finish_sets_succeeded_finished_at_and_counts(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "daily", DAY, environ={})
    run.counts["hotspots"] = 42
    runlog.finish(conn, run)
    row = fetch_run(conn, run.run_id)
    assert row["status"] == "succeeded"
    assert row["finished_at"] is not None
    assert row["counts"] == {"hotspots": 42}
    assert row["failed_step"] is None
    conn.close()


@pytest.mark.db
def test_fail_sets_failed_step_and_keeps_partial_counts(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "daily", DAY, environ={})
    run.counts["fetched"] = 7
    with pytest.raises(ValueError):
        with runlog.step(run, "load"):
            raise ValueError("secret-ish text")
    runlog.fail(conn, run)
    row = fetch_run(conn, run.run_id)
    assert row["status"] == "failed"
    assert row["failed_step"] == "load"
    assert row["finished_at"] is not None
    assert row["counts"] == {"fetched": 7}
    assert "secret-ish" not in repr(row)
    conn.close()


@pytest.mark.db
def test_start_abandons_only_stale_running_rows(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    stale = insert_row(conn, status="running", age="7 hours")
    recent = insert_row(conn, status="running", age="1 hour")
    done = insert_row(conn, status="succeeded", age="7 hours")
    runlog.start(conn, "daily", DAY, environ={})
    stale_row = fetch_run(conn, str(stale))
    assert stale_row["status"] == "abandoned"
    assert stale_row["finished_at"] is not None
    recent_row = fetch_run(conn, str(recent))
    assert recent_row["status"] == "running"
    assert recent_row["finished_at"] is None
    done_row = fetch_run(conn, str(done))
    assert done_row["status"] == "succeeded"
    assert done_row["finished_at"] is None
    conn.close()


@pytest.mark.db
def test_mark_abandoned_returns_count(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    insert_row(conn, status="running", age="7 hours")
    insert_row(conn, status="running", age="8 hours")
    assert runlog.mark_abandoned(conn) == 2
    assert runlog.mark_abandoned(conn) == 0
    conn.close()


@pytest.mark.db
def test_merge_counts_merges_top_level_keys(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "manual", DAY, environ={})
    runlog.merge_counts(conn, run.run_id, {"a": {"1000": 1}})
    runlog.merge_counts(conn, run.run_id, {"b": 2})
    assert fetch_run(conn, run.run_id)["counts"] == {"a": {"1000": 1}, "b": 2}
    runlog.merge_counts(conn, run.run_id, {"a": {"5000": 3}})
    assert fetch_run(conn, run.run_id)["counts"] == {"a": {"5000": 3}, "b": 2}
    assert run.counts == {}
    conn.close()


@pytest.mark.db
def test_merge_counts_rolls_back_with_caller_transaction(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "manual", DAY, environ={})
    with pytest.raises(RuntimeError):
        with conn.transaction():
            runlog.merge_counts(conn, run.run_id, {"x": 1})
            raise RuntimeError("boom")
    assert fetch_run(conn, run.run_id)["counts"] == {}
    conn.close()


@pytest.mark.db
def test_merge_counts_unknown_run_raises(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    with pytest.raises(LookupError):
        runlog.merge_counts(conn, str(uuid.uuid4()), {"x": 1})
    conn.close()


@pytest.mark.db
def test_finish_keeps_merged_keys_present_in_run_counts(db_dsn: str) -> None:
    conn = connect(db_dsn)
    migrate(conn)
    run = runlog.start(conn, "manual", DAY, environ={})
    runlog.merge_counts(conn, run.run_id, {"x": 1})
    run.counts.update({"x": 1, "y": 2})
    runlog.finish(conn, run)
    row = fetch_run(conn, run.run_id)
    assert row["counts"] == {"x": 1, "y": 2}
    assert row["status"] == "succeeded"
    conn.close()
