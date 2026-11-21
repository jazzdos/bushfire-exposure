"""The run log: one ``meta.run`` row per pipeline run.

``start`` records the run with its code and PostGIS environment, ``step``
notes which step failed, and ``finish`` or ``fail`` closes the row. A run
left ``running`` by a crash is marked ``abandoned`` by the next ``start``.
Exception text is never stored, since it could carry a secret.
``merge_counts`` adds counts to the stored row inside the caller's transaction.
"""

import contextlib
import hashlib
import os
import subprocess
import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

REPO_ROOT = Path(__file__).resolve().parents[2]
GIT_SHA_ENV = "FIRE_EXPOSURE_GIT_SHA"
UV_LOCK_SHA256_ENV = "FIRE_EXPOSURE_UV_LOCK_SHA256"
ABANDON_AFTER_HOURS = 6


@dataclass
class Run:
    """An in-progress run: its id, the counts so far and the failing step."""

    run_id: str
    counts: dict[str, Any] = field(default_factory=dict)
    failed_step: str | None = None


def git_sha(environ: Mapping[str, str] | None = None) -> str | None:
    """Return the code revision, or None when it cannot be determined.

    Uses ``FIRE_EXPOSURE_GIT_SHA`` when set and non-empty, else asks git in
    the repo root.
    """
    env = os.environ if environ is None else environ
    value = env.get(GIT_SHA_ENV, "")
    if value:
        return value
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=True,
            timeout=10,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return result.stdout.strip() or None


def uv_lock_sha256(environ: Mapping[str, str] | None = None) -> str | None:
    """Return the sha256 of ``uv.lock``, or None when there is no lock file.

    Uses ``FIRE_EXPOSURE_UV_LOCK_SHA256`` when set and non-empty.
    """
    env = os.environ if environ is None else environ
    value = env.get(UV_LOCK_SHA256_ENV, "")
    if value:
        return value
    lock = REPO_ROOT / "uv.lock"
    try:
        return hashlib.sha256(lock.read_bytes()).hexdigest()
    except OSError:
        return None


def mark_abandoned(
    conn: psycopg.Connection[Any], hours: int = ABANDON_AFTER_HOURS
) -> int:
    """Mark runs still ``running`` after `hours` as abandoned; return the count."""
    cur = conn.execute(
        "UPDATE meta.run SET status = 'abandoned', finished_at = now() "
        "WHERE status = 'running' AND started_at < now() - make_interval(hours => %s)",
        (hours,),
    )
    return cur.rowcount


def start(
    conn: psycopg.Connection[Any],
    kind: str,
    partition_date: date | None,
    environ: Mapping[str, str] | None = None,
) -> Run:
    """Abandon stale runs, then insert and return a new ``running`` run.

    `conn` is an autocommit connection, as returned by ``connect()``.
    """
    mark_abandoned(conn)
    run = Run(run_id=str(uuid.uuid4()))
    conn.execute(
        "INSERT INTO meta.run (run_id, kind, partition_date, git_sha, "
        "uv_lock_sha256, postgis_version, proj_version) "
        "VALUES (%s, %s, %s, %s, %s, postgis_full_version(), "
        "postgis_proj_version())",
        (run.run_id, kind, partition_date, git_sha(environ), uv_lock_sha256(environ)),
    )
    return run


# Adapted from accu-tracker/src/accu_tracker/monthly.py at e4ab580
@contextlib.contextmanager
def step(run: Run, name: str) -> Iterator[None]:
    """Record `name` as the failed step if the body raises; re-raise unchanged.

    The innermost step name wins: an outer step does not overwrite it.
    """
    try:
        yield
    except Exception:
        if run.failed_step is None:
            run.failed_step = name
        raise


def merge_counts(
    conn: psycopg.Connection[Any], run_id: str, counts: Mapping[str, Any]
) -> None:
    """Merge `counts` into the stored counts of a run, by top-level key.

    Keys in `counts` replace stored keys of the same name; other stored keys
    stay. The update runs in whatever transaction the caller has open on
    `conn`, so it commits or rolls back with the caller's work. It never
    touches a Run object: callers update `run.counts` themselves once their
    transaction commits, because `finish` overwrites the stored counts with
    `run.counts`.

    Raises LookupError when no meta.run row matches `run_id`.
    """
    cur = conn.execute(
        "UPDATE meta.run SET counts = counts || %s WHERE run_id = %s",
        (Jsonb(dict(counts)), run_id),
    )
    if cur.rowcount != 1:
        raise LookupError(f"no meta.run row for run {run_id}")


def finish(conn: psycopg.Connection[Any], run: Run) -> None:
    """Mark the run succeeded and store its counts."""
    conn.execute(
        "UPDATE meta.run SET status = 'succeeded', finished_at = now(), "
        "counts = %s WHERE run_id = %s",
        (Jsonb(run.counts), run.run_id),
    )


def fail(conn: psycopg.Connection[Any], run: Run) -> None:
    """Mark the run failed, storing the failing step and the partial counts."""
    conn.execute(
        "UPDATE meta.run SET status = 'failed', failed_step = %s, "
        "finished_at = now(), counts = %s WHERE run_id = %s",
        (run.failed_step, Jsonb(run.counts), run.run_id),
    )
