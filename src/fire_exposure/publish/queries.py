"""Read everything the site publishes in one read-only snapshot."""

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Final

import psycopg

from fire_exposure.exposure import DEFAULT_PROFILE, ExposureConfig
from fire_exposure.freshness import FRESHNESS_LIMIT, newest_hotspot

SQL_DIR: Final = Path(__file__).parent / "sql"
POA_SIMPLIFY_M: Final = 100.0
BUFFER_SIMPLIFY_M: Final = 100.0

type Row = tuple[Any, ...]
type PoaFeature = tuple[Row, str | None]
type PostalArea = tuple[str, str | None]
type BufferRow = tuple[int, int, str | None]


@dataclass(frozen=True, slots=True)
class Snapshot:
    """The published data as read in one transaction.

    `rows` holds every current exposure row, in the published column order.
    `poa_features` pairs each latest-date row with its simplified Postal Area
    outline as GeoJSON text. `postal_areas` has one entry per
    `ref.postal_area` row: poa_code_2021 and its simplified outline as GeoJSON
    text, ordered by code. `buffers` has one (radius_m, hotspots, geometry)
    entry per radius. `hotspots` holds (hotspot_id, acquired_at, sensor,
    confidence, frp, geometry) for the passing hotspots of the latest date.

    The status fields are `last_daily_run` (partition_date, status,
    failed_step, started_at, finished_at of the newest daily run, or None),
    `newest_hotspot` (the newest acquired_at in `core.hotspot`),
    `freshness_limit_hours`, and `verify_rows` (window_start, window_end,
    sensor, firms_count, dea_count, matched, match_rate, outcome for the
    newest DEA verify window, ordered by sensor).
    """

    rows: list[Row]
    latest_date: date | None
    poa_features: list[PoaFeature]
    postal_areas: list[PostalArea]
    buffers: list[BufferRow]
    hotspots: list[Row]
    radii: tuple[int, ...]
    last_daily_run: Row | None
    newest_hotspot: datetime | None
    freshness_limit_hours: int
    verify_rows: list[Row]


def _sql(name: str) -> str:
    return (SQL_DIR / name).read_text()


def read_snapshot(conn: psycopg.Connection[Any], config: ExposureConfig) -> Snapshot:
    """Read the current exposure rows and the latest date's map layers.

    `conn` must be an autocommit connection. Everything is read inside one
    REPEATABLE READ READ ONLY transaction so the files agree with each other.
    """
    profile = config.profiles[DEFAULT_PROFILE]
    radii = tuple(config.radii_m)
    conn.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
    try:
        rows = conn.execute(_sql("exposure_rows.sql")).fetchall()
        daily = conn.execute(_sql("last_daily_run.sql")).fetchone()
        status: dict[str, Any] = {
            "last_daily_run": None if daily is None else tuple(daily),
            "newest_hotspot": newest_hotspot(conn),
            "freshness_limit_hours": int(FRESHNESS_LIMIT.total_seconds() // 3600),
            "verify_rows": [
                tuple(r) for r in conn.execute(_sql("verify_latest.sql")).fetchall()
            ],
            "postal_areas": [
                (r[0], r[1])
                for r in conn.execute(
                    _sql("postal_areas.sql"), {"tolerance_m": POA_SIMPLIFY_M}
                ).fetchall()
            ],
        }
        latest_row = conn.execute(
            "SELECT max(utc_date) FROM mart.exposure_current"
        ).fetchone()
        latest: date | None = latest_row[0] if latest_row is not None else None
        if latest is None:
            return Snapshot(
                rows=rows,
                latest_date=None,
                poa_features=[],
                buffers=[(radius, 0, None) for radius in radii],
                hotspots=[],
                radii=radii,
                **status,
            )
        filters = {
            "utc_date": latest,
            "viirs_confidence": list(profile.viirs_confidence),
            "modis_min_confidence_pct": profile.modis_min_confidence_pct,
            "sp_excluded_types": list(profile.sp_excluded_types),
            "apply_static_mask": profile.apply_static_mask,
        }
        features = conn.execute(
            _sql("poa_features.sql"),
            {"utc_date": latest, "tolerance_m": POA_SIMPLIFY_M},
        ).fetchall()
        buffers = conn.execute(
            _sql("buffers.sql"),
            {**filters, "radii": list(radii), "tolerance_m": BUFFER_SIMPLIFY_M},
        ).fetchall()
        hotspots = conn.execute(_sql("hotspots.sql"), filters).fetchall()
        return Snapshot(
            rows=rows,
            latest_date=latest,
            poa_features=[(tuple(f[:9]), f[9]) for f in features],
            buffers=[(b[0], b[1], b[2]) for b in buffers],
            hotspots=[tuple(h) for h in hotspots],
            radii=radii,
            **status,
        )
    finally:
        conn.execute("ROLLBACK")
