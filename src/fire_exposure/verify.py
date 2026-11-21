"""Weekly verification of FIRMS VIIRS detections against Digital Earth Australia.

For each seven day window (half open, UTC dates, ending on a Monday) and each
VIIRS sensor, count the FIRMS detections in core.hotspot, count the DEA
detections for the same satellite, and count how many FIRMS detections have a
DEA partner within 1000 m (projected metres, EPSG:9473) and 30 minutes. The
result is one append only row per window and sensor in meta.verify, with outcome
`pass` at or above the threshold in checks.toml and `advisory` below it. When DEA
cannot be fetched the row is `missed` with NULL figures, and a later run checks
that window again for up to eight weeks. All SQL for the feature is here.
"""

import contextlib
import time
import tomllib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any, Final

import psycopg

from fire_exposure import checks, http, landing, runlog
from fire_exposure.config import Paths
from fire_exposure.sources import dea, firms

WINDOW_DAYS: Final = 7
RECHECK_DAYS: Final = 56
MATCH_RADIUS_M: Final = 1000
MATCH_MINUTES: Final = 30
FETCH_PAD: Final = timedelta(minutes=MATCH_MINUTES)
SENSORS: Final = tuple(dea.SENSOR_SATELLITES)
LANDING_DATASET: Final = "dea_hotspots"
OUTCOME_PASS: Final = "pass"
OUTCOME_ADVISORY: Final = "advisory"
OUTCOME_MISSED: Final = "missed"

_CREATE_TEMP = """
CREATE TEMP TABLE verify_dea_detection (
    satellite text NOT NULL,
    acquired_at timestamptz NOT NULL,
    longitude double precision NOT NULL,
    latitude double precision NOT NULL,
    geom geometry(Point, 9473) GENERATED ALWAYS AS (
        ST_Transform(ST_SetSRID(ST_MakePoint(longitude, latitude), 4326), 9473)
    ) STORED
) ON COMMIT DROP
"""
_COPY_DEA = (
    "COPY verify_dea_detection (satellite, acquired_at, longitude, latitude) FROM STDIN"
)
_DEA_COUNT = """
SELECT count(*) FROM verify_dea_detection
WHERE satellite = %(satellite)s
  AND acquired_at >= %(start)s AND acquired_at < %(end)s
"""
_MATCH = """
SELECT count(*), count(*) FILTER (WHERE partnered)
FROM (
    SELECT EXISTS (
        SELECT 1 FROM verify_dea_detection d
        WHERE d.satellite = %(satellite)s
          AND ST_DWithin(d.geom, h.geom, %(radius)s::double precision)
          AND d.acquired_at BETWEEN h.acquired_at - make_interval(mins => %(minutes)s)
                                AND h.acquired_at + make_interval(mins => %(minutes)s)
    ) AS partnered
    FROM core.hotspot h
    WHERE h.sensor = %(sensor)s
      AND h.acquired_at >= %(start)s AND h.acquired_at < %(end)s
) t
"""
_INSERT = """
INSERT INTO meta.verify
    (run_id, window_start, window_end, sensor, firms_count, dea_count, matched,
     match_rate, outcome)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
_MISSED_WINDOWS = """
SELECT DISTINCT window_start FROM meta.verify_latest
WHERE outcome = 'missed' AND window_start BETWEEN %s AND %s
ORDER BY window_start
"""


class VerifyConfigError(ValueError):
    """checks.toml has no usable [verify.dea] min_match_rate."""


@dataclass(frozen=True, slots=True)
class Window:
    """A half open window [start, end) of UTC dates, seven days long."""

    start: date
    end: date

    @property
    def start_at(self) -> datetime:
        return datetime.combine(self.start, datetime.min.time(), tzinfo=UTC)

    @property
    def end_at(self) -> datetime:
        return datetime.combine(self.end, datetime.min.time(), tzinfo=UTC)


@dataclass(frozen=True, slots=True)
class VerifyRow:
    """One meta.verify row; the four figures are None for a missed window."""

    window_start: date
    window_end: date
    sensor: str
    firms_count: int | None
    dea_count: int | None
    matched: int | None
    match_rate: float | None
    outcome: str


@dataclass(frozen=True, slots=True)
class VerifyResult:
    """Every row a run wrote, in order."""

    run_id: str
    rows: tuple[VerifyRow, ...]

    @property
    def exit_code(self) -> int:
        """EXIT_ADVISORY when any row is advisory or missed, else EXIT_OK."""
        flagged = any(r.outcome != OUTCOME_PASS for r in self.rows)
        return checks.EXIT_ADVISORY if flagged else checks.EXIT_OK


def current_window(run_date: date) -> Window:
    """The window ending on the most recent Monday on or before `run_date`."""
    end = run_date - timedelta(days=run_date.weekday())
    return Window(start=end - timedelta(days=WINDOW_DAYS), end=end)


def load_min_match_rate(path: Path = checks.CHECKS_PATH) -> float:
    """Read `[verify.dea] min_match_rate`, a number in (0, 1].

    Raises:
        VerifyConfigError: The key is missing, not a number or out of range.
    """
    with path.open("rb") as handle:
        data = tomllib.load(handle)
    verify = data.get("verify")
    section = verify.get("dea") if isinstance(verify, dict) else None
    value = section.get("min_match_rate") if isinstance(section, dict) else None
    if value is None:
        raise VerifyConfigError("checks.toml has no [verify.dea] min_match_rate")
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise VerifyConfigError("[verify.dea] min_match_rate must be a number")
    if not 0 < value <= 1:
        raise VerifyConfigError("[verify.dea] min_match_rate must be in (0, 1]")
    return float(value)


def pending_windows(conn: psycopg.Connection[Any], current: Window) -> list[Window]:
    """Windows to verify: missed ones from the last eight weeks, then `current`.

    A window is re-checked while its newest row for any sensor is `missed`.
    """
    low = current.start - timedelta(days=RECHECK_DAYS)
    high = current.start - timedelta(days=WINDOW_DAYS)
    starts = [row[0] for row in conn.execute(_MISSED_WINDOWS, (low, high)).fetchall()]
    older = [
        Window(start, start + timedelta(days=WINDOW_DAYS))
        for start in starts
        if start != current.start
    ]
    return [*older, current]


def _outcome(
    firms_count: int, dea_count: int, matched: int, min_match_rate: float
) -> tuple[float | None, str]:
    if firms_count == 0:
        return None, OUTCOME_PASS if dea_count == 0 else OUTCOME_ADVISORY
    rate = matched / firms_count
    return rate, OUTCOME_PASS if rate >= min_match_rate else OUTCOME_ADVISORY


def _load_detections(
    conn: psycopg.Connection[Any], detections: Sequence[dea.Detection]
) -> None:
    conn.execute(_CREATE_TEMP)
    with conn.cursor() as cursor, cursor.copy(_COPY_DEA) as copy:
        for d in detections:
            copy.write_row((d.satellite, d.acquired_at, d.longitude, d.latitude))
    conn.execute("CREATE INDEX ON verify_dea_detection USING gist (geom)")
    conn.execute("ANALYZE verify_dea_detection")


def _count_sensor(
    conn: psycopg.Connection[Any], window: Window, sensor: str
) -> tuple[int, int, int]:
    params = {
        "sensor": sensor,
        "satellite": dea.SENSOR_SATELLITES[sensor],
        "start": window.start_at,
        "end": window.end_at,
        "radius": MATCH_RADIUS_M,
        "minutes": MATCH_MINUTES,
    }
    dea_row = conn.execute(_DEA_COUNT, params).fetchone()
    match_row = conn.execute(_MATCH, params).fetchone()
    assert dea_row is not None and match_row is not None  # aggregates always yield
    return int(match_row[0]), int(dea_row[0]), int(match_row[1])


def _insert(
    conn: psycopg.Connection[Any], run: runlog.Run, row: VerifyRow
) -> VerifyRow:
    conn.execute(
        _INSERT,
        (
            run.run_id,
            row.window_start,
            row.window_end,
            row.sensor,
            row.firms_count,
            row.dea_count,
            row.matched,
            row.match_rate,
            row.outcome,
        ),
    )
    return row


def _write_matches(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    window: Window,
    detections: Sequence[dea.Detection],
    min_match_rate: float,
) -> list[VerifyRow]:
    rows: list[VerifyRow] = []
    with conn.transaction():
        _load_detections(conn, detections)
        for sensor in SENSORS:
            with runlog.step(run, f"match:{sensor}"):
                firms_count, dea_count, matched = _count_sensor(conn, window, sensor)
                rate, outcome = _outcome(
                    firms_count, dea_count, matched, min_match_rate
                )
                rows.append(
                    _insert(
                        conn,
                        run,
                        VerifyRow(
                            window.start,
                            window.end,
                            sensor,
                            firms_count,
                            dea_count,
                            matched,
                            rate,
                            outcome,
                        ),
                    )
                )
    return rows


def _write_missed(
    conn: psycopg.Connection[Any], run: runlog.Run, window: Window
) -> list[VerifyRow]:
    with conn.transaction():
        return [
            _insert(
                conn,
                run,
                VerifyRow(
                    window.start, window.end, s, None, None, None, None, OUTCOME_MISSED
                ),
            )
            for s in SENSORS
        ]


def _fetch_detections(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    window: Window,
    *,
    bbox: firms.Bbox,
    paths: Paths,
    opener: dea.Opener | None,
    stamp: datetime,
    sleep: Callable[[float], None],
    page_size: int,
) -> list[dea.Detection]:
    detections: list[dea.Detection] = []
    with runlog.step(run, "fetch:dea"):
        pages = dea.fetch_pages(
            bbox,
            window.start_at - FETCH_PAD,
            window.end_at + FETCH_PAD,
            opener,
            page_size=page_size,
            sleep=sleep,
        )
        for page in pages:
            name = f"hotspots_{window.start}_{window.end}_p{page.index:03d}.json"
            landed = landing.store_raw(
                LANDING_DATASET, stamp, name, page.body, paths=paths
            )
            landing.record_fetch(
                conn,
                url=page.url,
                landed=landed,
                fetched_at=stamp,
                run_id=run.run_id,
            )
            detections.extend(dea.parse_page(page.body))
    return detections


def _verify_windows(
    conn: psycopg.Connection[Any],
    run: runlog.Run,
    run_date: date,
    *,
    paths: Paths,
    opener: dea.Opener | None,
    min_match_rate: float,
    area_key: str,
    now: Callable[[], datetime],
    sleep: Callable[[float], None],
    page_size: int,
) -> list[VerifyRow]:
    bbox = firms.load_areas()[area_key].bbox
    rows: list[VerifyRow] = []
    outcomes: dict[str, dict[str, str]] = {}
    run.counts["windows"] = outcomes
    for window in pending_windows(conn, current_window(run_date)):
        try:
            detections = _fetch_detections(
                conn,
                run,
                window,
                bbox=bbox,
                paths=paths,
                opener=opener,
                stamp=now(),
                sleep=sleep,
                page_size=page_size,
            )
        except (dea.DeaError, http.FetchError) as exc:
            run.failed_step = None
            run.counts.setdefault("missed", []).append(
                {"window": str(window.start), "error": type(exc).__name__}
            )
            written = _write_missed(conn, run, window)
        else:
            written = _write_matches(conn, run, window, detections, min_match_rate)
        outcomes[str(window.start)] = {r.sensor: r.outcome for r in written}
        rows.extend(written)
    return rows


def run_verify(
    conn: psycopg.Connection[Any],
    run_date: date,
    *,
    paths: Paths,
    opener: dea.Opener | None,
    min_match_rate: float | None = None,
    area_key: str = "wa",
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sleep: Callable[[float], None] = time.sleep,
    page_size: int = dea.DEFAULT_PAGE_SIZE,
) -> VerifyResult:
    """Verify the current window and any recent missed windows; one meta.run row.

    A DEA fetch failure (DeaError or FetchError) writes `missed` rows and the run
    goes on; any other error marks the run failed and is raised.

    Raises:
        VerifyConfigError: No usable threshold in checks.toml.
    """
    threshold = load_min_match_rate() if min_match_rate is None else min_match_rate
    run = runlog.start(conn, "verify", run_date)
    try:
        rows = _verify_windows(
            conn,
            run,
            run_date,
            paths=paths,
            opener=opener,
            min_match_rate=threshold,
            area_key=area_key,
            now=now,
            sleep=sleep,
            page_size=page_size,
        )
    except Exception:
        with contextlib.suppress(Exception):
            runlog.fail(conn, run)
        raise
    runlog.finish(conn, run)
    return VerifyResult(run_id=run.run_id, rows=tuple(rows))
