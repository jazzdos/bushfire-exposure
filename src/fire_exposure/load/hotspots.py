"""Replace one (sensor, UTC date) slice of FIRMS hotspots in one transaction.

Re-run rules:

1. The same body again (same product and sha256) changes nothing.
2. An SP body replaces an NRT slice; an NRT body never overwrites an SP slice.
3. An empty body never silently wipes a non-empty slice; the caller must pass
   `allow_empty`. An empty SP body over an NRT slice is authoritative, because
   SP reprocessing can remove every NRT detection of a day.
4. Every row must fall on the slice's UTC date; one that does not refuses the
   whole body.
5. Identical duplicate rows are collapsed. Same-id rows with differing values
   are separate FIRMS detections that share a hotspot_id (same location to 5
   dp, same minute, same instrument and satellite). The row with the higher
   `confidence_pct` is kept, ties go to the higher `frp`, and any remaining tie
   keeps the first seen. The kept row takes the first-seen position. Each
   discarded row is counted in `conflicts_resolved` and logged at WARNING.
6. The delete, the copy and the slice upsert share one transaction, so a crash
   mid-load leaves the previous rows. A per-date advisory lock serialises
   loaders touching the same UTC date, across sensors.
7. After the slice commits (including unchanged and empty outcomes)
   `core.hotspot` is analyzed in its own statement, outside the transaction, so
   a date loaded seconds before the exposure step has planner statistics before
   autovacuum runs.
"""

import dataclasses
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

import psycopg
from psycopg.pq import TransactionStatus

from fire_exposure.sources.firms_parse import SOURCES, Hotspot

logger = logging.getLogger(__name__)

DATE_LOCK_NAMESPACE = 0x46455850  # first int4 key of the date lock (ASCII 'FEXP')

_SHA256 = re.compile(r"[0-9a-f]{64}")


class HotspotLoadError(Exception):
    """Base class for hotspot loader refusals and failures."""


class SliceDowngradeError(HotspotLoadError):
    """An NRT body was offered for a slice that already holds SP."""


class EmptySliceError(HotspotLoadError):
    """An empty body was offered over a non-empty slice without `allow_empty`."""


class SliceDateError(HotspotLoadError):
    """A row's UTC date differs from the slice date, or its time is naive."""


@dataclass(frozen=True, slots=True)
class SliceMeta:
    """Provenance of one body: its product, source, version, checksum and run."""

    product: Literal["NRT", "SP"]
    source: str
    version: str
    sha256: str
    run_id: str | None = None


@dataclass(frozen=True, slots=True)
class SliceLoadResult:
    """What `replace_slice` did and how many rows the slice now holds."""

    action: Literal["created", "replaced", "unchanged"]
    row_count: int
    duplicates_collapsed: int
    conflicts_resolved: int = 0


def date_lock_key(utc_date: date) -> tuple[int, int]:
    """Return the advisory lock key for a UTC date, shared by every sensor."""
    return (DATE_LOCK_NAMESPACE, utc_date.toordinal())


def validate_slice(
    sensor: str,
    utc_date: date,
    body_meta: SliceMeta,
    rows: Sequence[Hotspot],
) -> tuple[tuple[Hotspot, ...], int, int]:
    """Check a body without touching the database.

    Returns the unique rows in first-seen order, the number of identical
    duplicates collapsed, and the number of conflicting same-id rows discarded
    (rule 5: higher confidence_pct wins, then higher frp, then first seen).
    """
    if isinstance(utc_date, datetime) or not isinstance(utc_date, date):
        raise TypeError(f"utc_date must be a date, got {type(utc_date).__name__}")
    if body_meta.product not in ("NRT", "SP"):
        raise ValueError(f"product must be NRT or SP, got {body_meta.product!r}")
    if not _SHA256.fullmatch(body_meta.sha256):
        raise ValueError("sha256 must be 64 lowercase hex characters")
    if body_meta.source != f"{sensor}_{body_meta.product}":
        raise ValueError(
            f"source {body_meta.source!r} does not match {sensor}_{body_meta.product}"
        )
    if body_meta.source not in SOURCES:
        raise ValueError(f"unknown FIRMS source {body_meta.source!r}")
    if not body_meta.version:
        raise ValueError("version must not be empty")

    kept: dict[str, Hotspot] = {}
    collapsed = 0
    conflicts_resolved = 0
    for row in rows:
        at = row.acquired_at
        if at.tzinfo is None or at.utcoffset() is None:
            raise SliceDateError(f"hotspot_id {row.hotspot_id} has a naive acquired_at")
        row_date = at.astimezone(UTC).date()
        if row_date != utc_date:
            raise SliceDateError(
                f"hotspot_id {row.hotspot_id} is on UTC date {row_date.isoformat()}, "
                f"not the slice date {utc_date.isoformat()}"
            )
        first = kept.get(row.hotspot_id)
        if first is None:
            kept[row.hotspot_id] = row
        elif first == row:
            collapsed += 1
        else:
            differing = ", ".join(
                f.name
                for f in dataclasses.fields(Hotspot)
                if getattr(first, f.name) != getattr(row, f.name)
            )
            conflicts_resolved += 1
            logger.warning(
                "hotspot_id %s appears twice with different values in: %s",
                row.hotspot_id,
                differing,
            )
            if (row.confidence_pct, row.frp) > (first.confidence_pct, first.frp):
                kept[row.hotspot_id] = row
    if collapsed:
        logger.info(
            "collapsed %d identical duplicate rows for %s %s",
            collapsed,
            sensor,
            utc_date.isoformat(),
        )
    return tuple(kept.values()), collapsed, conflicts_resolved


def copy_rows(
    conn: psycopg.Connection[Any],
    sensor: str,
    utc_date: date,
    rows: Sequence[Hotspot],
) -> int:
    """Stage rows by COPY and insert them into core.hotspot; return rows inserted.

    Runs inside the caller's transaction. COPY cannot call functions, so the
    rows pass through a temporary table that builds the geometry.
    """
    conn.execute(
        "CREATE TEMP TABLE hotspot_stage ("
        "hotspot_id text, longitude float8, latitude float8, "
        "acquired_at timestamptz, instrument text, satellite text, "
        "confidence text, confidence_pct float8, frp float8, scan float8, "
        "track float8, daynight text, version text, type smallint, "
        "bright_ti4 float8, bright_ti5 float8, brightness float8, "
        "bright_t31 float8"
        ") ON COMMIT DROP"
    )
    with conn.cursor() as cur:
        with cur.copy(
            "COPY hotspot_stage (hotspot_id, longitude, latitude, acquired_at, "
            "instrument, satellite, confidence, confidence_pct, frp, scan, track, "
            "daynight, version, type, bright_ti4, bright_ti5, brightness, bright_t31) "
            "FROM STDIN"
        ) as copy:
            for r in rows:
                copy.write_row(
                    (
                        r.hotspot_id,
                        r.lon,
                        r.lat,
                        r.acquired_at,
                        r.instrument,
                        r.satellite,
                        r.confidence_raw,
                        r.confidence_pct,
                        r.frp,
                        r.scan,
                        r.track,
                        r.daynight,
                        r.version,
                        r.type,
                        r.bright_ti4,
                        r.bright_ti5,
                        r.brightness,
                        r.bright_t31,
                    )
                )
        cur.execute(
            "INSERT INTO core.hotspot (hotspot_id, sensor, utc_date, longitude, "
            "latitude, acquired_at, instrument, satellite, confidence, "
            "confidence_pct, frp, scan, track, daynight, version, type, bright_ti4, "
            "bright_ti5, brightness, bright_t31, geom) "
            "SELECT hotspot_id, %s, %s, longitude, latitude, acquired_at, "
            "instrument, satellite, confidence, confidence_pct, frp, scan, track, "
            "daynight, version, type, bright_ti4, bright_ti5, brightness, bright_t31, "
            "ST_Transform(ST_SetSRID(ST_MakePoint(longitude, latitude), 4326), 9473) "
            "FROM hotspot_stage ORDER BY hotspot_id",
            (sensor, utc_date),
        )
        return cur.rowcount


def analyze_hotspots(conn: psycopg.Connection[Any]) -> None:
    """Run `ANALYZE core.hotspot` as its own autocommit statement.

    This gives the planner statistics for a newly loaded date before the
    exposure step runs. It must never run inside a transaction that holds other
    work, because ANALYZE holds ShareUpdateExclusiveLock until commit and that
    lock conflicts with itself. ANALYZE samples a fixed number of rows, so it
    stays cheap. A failure is logged, not raised: the load has committed and
    stale statistics only cost speed.
    """
    try:
        conn.execute("ANALYZE core.hotspot")
    except psycopg.Error:
        logger.warning(
            "ANALYZE core.hotspot failed; the planner may use stale statistics",
            exc_info=True,
        )


def _replace_in_transaction(
    conn: psycopg.Connection[Any],
    sensor: str,
    utc_date: date,
    body_meta: SliceMeta,
    unique: Sequence[Hotspot],
    collapsed: int,
    conflicts_resolved: int,
    allow_empty: bool,
) -> SliceLoadResult:
    """Delete, copy and upsert one slice in a single transaction."""
    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", date_lock_key(utc_date))
        existing = conn.execute(
            "SELECT product, sha256, row_count FROM core.hotspot_slice "
            "WHERE sensor = %s AND utc_date = %s FOR UPDATE",
            (sensor, utc_date),
        ).fetchone()
        if existing is not None:
            old_product, old_sha, old_count = existing
            if old_product == "SP" and body_meta.product == "NRT":
                raise SliceDowngradeError(
                    f"refusing an NRT body over the SP slice for "
                    f"{sensor} {utc_date.isoformat()}"
                )
            if old_sha == body_meta.sha256 and old_product == body_meta.product:
                return SliceLoadResult(
                    "unchanged", old_count, collapsed, conflicts_resolved
                )
            sp_over_nrt = body_meta.product == "SP" and old_product == "NRT"
            if not unique and old_count > 0 and not allow_empty and not sp_over_nrt:
                raise EmptySliceError(
                    f"refusing an empty body over {old_count} rows for "
                    f"{sensor} {utc_date.isoformat()} without allow_empty"
                )
        conn.execute(
            "DELETE FROM core.hotspot WHERE sensor = %s AND utc_date = %s",
            (sensor, utc_date),
        )
        inserted = copy_rows(conn, sensor, utc_date, unique)
        if inserted != len(unique):
            raise HotspotLoadError(
                f"inserted {inserted} rows for {sensor} {utc_date.isoformat()}, "
                f"expected {len(unique)}"
            )
        conn.execute(
            "INSERT INTO core.hotspot_slice (sensor, utc_date, product, source, "
            "version, sha256, row_count, run_id, loaded_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, now()) "
            "ON CONFLICT (sensor, utc_date) DO UPDATE SET "
            "product = EXCLUDED.product, source = EXCLUDED.source, "
            "version = EXCLUDED.version, sha256 = EXCLUDED.sha256, "
            "row_count = EXCLUDED.row_count, run_id = EXCLUDED.run_id, "
            "loaded_at = EXCLUDED.loaded_at",
            (
                sensor,
                utc_date,
                body_meta.product,
                body_meta.source,
                body_meta.version,
                body_meta.sha256,
                len(unique),
                body_meta.run_id,
            ),
        )
    return SliceLoadResult(
        "replaced" if existing is not None else "created",
        len(unique),
        collapsed,
        conflicts_resolved,
    )


def replace_slice(
    conn: psycopg.Connection[Any],
    sensor: str,
    utc_date: date,
    body_meta: SliceMeta,
    rows: Sequence[Hotspot],
    *,
    allow_empty: bool = False,
) -> SliceLoadResult:
    """Replace the (sensor, utc_date) slice with `rows` in one transaction.

    `conn` must be an autocommit connection, as returned by `connect()`. Once
    the transaction commits, `core.hotspot` is analyzed (rule 7).
    """
    if not conn.autocommit:
        raise RuntimeError(
            "replace_slice() needs an autocommit connection (use connect()); "
            "otherwise the slice would not commit as one transaction"
        )
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError(
            "replace_slice() needs a connection that is not in a transaction"
        )
    unique, collapsed, conflicts_resolved = validate_slice(
        sensor, utc_date, body_meta, rows
    )

    result = _replace_in_transaction(
        conn,
        sensor,
        utc_date,
        body_meta,
        unique,
        collapsed,
        conflicts_resolved,
        allow_empty,
    )
    analyze_hotspots(conn)
    return result
