"""Database connection and the forward-only SQL migration runner."""

import hashlib
import re
from pathlib import Path
from typing import Any

import psycopg
from psycopg.pq import TransactionStatus

MIGRATION_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
DEFAULT_MIGRATIONS_DIR = Path(__file__).parent / "sql" / "migrations"


class MigrationChecksumError(Exception):
    """An applied migration file no longer matches its recorded checksum."""


def connect(dsn: str) -> psycopg.Connection[Any]:
    """Open an autocommit connection to the database at `dsn`."""
    return psycopg.connect(dsn, autocommit=True)


def discover_migrations(directory: Path) -> list[tuple[int, str, Path]]:
    """Return (version, name, path) for each migration file, ascending by version."""
    found: dict[int, tuple[int, str, Path]] = {}
    for path in sorted(directory.glob("*.sql")):
        match = MIGRATION_NAME.match(path.name)
        if match is None:
            raise ValueError(
                f"migration file name {path.name!r} must match NNNN_slug.sql"
            )
        version = int(match.group(1))
        if version in found:
            raise ValueError(
                f"duplicate migration version {version:04d}: "
                f"{found[version][2].name} and {path.name}"
            )
        found[version] = (version, match.group(2), path)
    return [found[version] for version in sorted(found)]


def migrate(
    conn: psycopg.Connection[Any], migrations_dir: Path | None = None
) -> list[int]:
    """Apply every unapplied migration in `migrations_dir`; return the versions.

    `conn` must be an autocommit connection, as returned by `connect()`.
    """
    directory = DEFAULT_MIGRATIONS_DIR if migrations_dir is None else migrations_dir
    migrations = discover_migrations(directory)

    if not conn.autocommit:
        raise RuntimeError(
            "migrate() needs an autocommit connection (use connect()); "
            "otherwise migrations would run inside one outer transaction "
            "and never commit"
        )
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError("migrate() needs a connection that is not in a transaction")

    with conn.transaction():
        conn.execute("CREATE SCHEMA IF NOT EXISTS meta")
        conn.execute(
            "CREATE TABLE IF NOT EXISTS meta.schema_migrations ("
            "version integer PRIMARY KEY, "
            "name text NOT NULL, "
            "sha256 text NOT NULL, "
            "applied_at timestamptz NOT NULL DEFAULT now())"
        )
    applied = {
        int(version): str(sha256)
        for version, sha256 in conn.execute(
            "SELECT version, sha256 FROM meta.schema_migrations"
        ).fetchall()
    }

    contents = {version: path.read_bytes() for version, _, path in migrations}
    for version, _, path in migrations:
        recorded = applied.get(version)
        if (
            recorded is not None
            and hashlib.sha256(contents[version]).hexdigest() != recorded
        ):
            raise MigrationChecksumError(
                f"migration {version:04d} ({path.name}) changed after it was applied"
            )

    done: list[int] = []
    for version, name, _ in migrations:
        if version in applied:
            continue
        raw = contents[version]
        with conn.transaction():
            conn.execute(raw.decode())
            conn.execute(
                "INSERT INTO meta.schema_migrations (version, name, sha256) "
                "VALUES (%s, %s, %s)",
                (version, name, hashlib.sha256(raw).hexdigest()),
            )
        done.append(version)
    return done
