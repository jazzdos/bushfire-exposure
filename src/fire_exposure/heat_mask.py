"""Build ref.static_heat_source from the detection history in core.hotspot.

The mask is rebuilt whole, never edited. The rule (design section 6) is:

1. A cell is a 1 km square of EPSG:9473, named `ix_iy` from the floor of its
   corner coordinates divided by the cell size.
2. Every `core.hotspot` row counts, NRT and SP, every sensor, every type and
   every confidence. Rows reduce to distinct (cell, UTC date) pairs.
3. A window starts on a detection day and covers that day and the next 364.
   It qualifies when it holds at least `min_days` distinct days spread over at
   least `min_months` distinct calendar months. Both tests use the same window.
4. A cell is masked when any window qualifies.
5. SP type 2 detections never trigger a mask. Their count per cell over the
   whole history goes into `reason` only.

The thresholds live in the `[heat_mask]` table of profiles.toml. The window
length and cell size are constants here. The rule is one SQL file,
`sql/transforms/static_heat_cells.sql`, shared by the build and by read-only
reports. `reason` carries no timestamps, and `built_at` is left out of the
checksum, so a rebuild from the same history has the same checksum.

`build_heat_mask` runs in one transaction under its own advisory lock: it
deletes every row, inserts the masked cells and records the result in
meta.run.counts when given a run.
"""

import logging
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import psycopg
from psycopg.pq import TransactionStatus

from fire_exposure import runlog
from fire_exposure.exposure import PROFILES_PATH

logger = logging.getLogger(__name__)

CELL_SIZE_M: Final = 1000
WINDOW_DAYS: Final = 365
LOCK_NAMESPACE: Final = 0x4645484D  # first int4 key of the mask lock (ASCII 'FEHM')
CELLS_SQL_PATH: Final = (
    Path(__file__).parent / "sql" / "transforms" / "static_heat_cells.sql"
)

_KEYS: Final = frozenset({"min_days", "min_months"})
_MAX_MONTHS: Final = 13  # a 365-day window touches at most 13 calendar months


class HeatMaskConfigError(ValueError):
    """The [heat_mask] table of profiles.toml is missing or malformed."""


@dataclass(frozen=True, slots=True)
class HeatMaskConfig:
    """Thresholds a 365-day window must meet to mask its cell."""

    min_days: int
    min_months: int


@dataclass(frozen=True, slots=True)
class HeatMaskResult:
    """What `build_heat_mask` wrote."""

    cells: int
    checksum: str
    min_days: int
    min_months: int


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def load_heat_mask_config(path: Path = PROFILES_PATH) -> HeatMaskConfig:
    """Read and validate the `[heat_mask]` table at `path`."""
    with path.open("rb") as handle:
        data: dict[str, Any] = tomllib.load(handle)
    raw = data.get("heat_mask")
    if not isinstance(raw, dict):
        raise HeatMaskConfigError("profiles.toml needs a [heat_mask] table")
    missing = sorted(_KEYS - raw.keys())
    unknown = sorted(raw.keys() - _KEYS)
    if missing:
        raise HeatMaskConfigError(f"heat_mask: missing keys {missing}")
    if unknown:
        raise HeatMaskConfigError(f"heat_mask: unknown keys {unknown}")
    for key in sorted(_KEYS):
        if not _is_int(raw[key]):
            raise HeatMaskConfigError(f"heat_mask: {key} must be an integer")
    min_days, min_months = raw["min_days"], raw["min_months"]
    if min_days < 1:
        raise HeatMaskConfigError("heat_mask: min_days must be at least 1")
    if not 1 <= min_months <= _MAX_MONTHS:
        raise HeatMaskConfigError(
            f"heat_mask: min_months must be from 1 to {_MAX_MONTHS}"
        )
    return HeatMaskConfig(min_days=min_days, min_months=min_months)


_CHECKSUM_SQL: Final = (
    "SELECT encode(sha256(convert_to(coalesce(string_agg("
    "cell_id || '|' || ST_AsText(geom) || '|' || reason, E'\\n' "
    "ORDER BY cell_id), ''), 'UTF8')), 'hex'), count(*) "
    "FROM ref.static_heat_source"
)


def mask_checksum(conn: psycopg.Connection[Any]) -> tuple[str, int]:
    """Return the content hash of ref.static_heat_source and its row count.

    The hash covers cell_id, geometry and reason, not built_at. An empty table
    hashes the empty string.
    """
    row = conn.execute(_CHECKSUM_SQL).fetchone()
    assert row is not None
    return str(row[0]), int(row[1])


def build_heat_mask(
    conn: psycopg.Connection[Any],
    run: runlog.Run | None = None,
    *,
    config: HeatMaskConfig | None = None,
) -> HeatMaskResult:
    """Replace ref.static_heat_source with the cells the rule masks.

    `conn` must be an autocommit connection, as returned by `connect()`. When
    `run` is given, the result is merged into its counts under
    `static_heat_source`, and `run.counts` changes only after the transaction
    commits.
    """
    if not conn.autocommit:
        raise RuntimeError(
            "build_heat_mask() needs an autocommit connection (use connect()); "
            "otherwise the build would not commit as one transaction"
        )
    if conn.info.transaction_status != TransactionStatus.IDLE:
        raise RuntimeError(
            "build_heat_mask() needs a connection that is not in a transaction"
        )
    cfg = config or load_heat_mask_config()
    cells_sql = CELLS_SQL_PATH.read_text()
    params = {
        "cell_size_m": CELL_SIZE_M,
        "window_days": WINDOW_DAYS,
        "min_days": cfg.min_days,
        "min_months": cfg.min_months,
        "cell_filter": None,
    }
    insert = (
        "INSERT INTO ref.static_heat_source (cell_id, geom, reason) "
        "SELECT q.cell_id, ST_MakeEnvelope("
        "q.ix::float8 * %(cell_size_m)s, q.iy::float8 * %(cell_size_m)s, "
        "(q.ix + 1)::float8 * %(cell_size_m)s, "
        "(q.iy + 1)::float8 * %(cell_size_m)s, 9473), q.reason "
        f"FROM (\n{cells_sql}\n) AS q WHERE q.masked"
    )

    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s, %s)", (LOCK_NAMESPACE, 0))
        conn.execute("DELETE FROM ref.static_heat_source")
        conn.execute(insert, params)
        checksum, cells = mask_checksum(conn)
        counts = {
            "cells": cells,
            "checksum": checksum,
            "min_days": cfg.min_days,
            "min_months": cfg.min_months,
        }
        if run is not None:
            runlog.merge_counts(conn, run.run_id, {"static_heat_source": counts})

    if run is not None:
        run.counts["static_heat_source"] = counts
    logger.info(
        "static heat mask cells=%d min_days=%d min_months=%d checksum=%s",
        cells,
        cfg.min_days,
        cfg.min_months,
        checksum,
    )
    return HeatMaskResult(
        cells=cells,
        checksum=checksum,
        min_days=cfg.min_days,
        min_months=cfg.min_months,
    )
