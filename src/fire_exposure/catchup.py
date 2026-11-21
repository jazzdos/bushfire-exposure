"""SP catch-up: which NRT slices FIRMS standard processing now covers.

FIRMS replaces near real time data with standard processing (SP) data two to
five months later, published as a separate source `<SENSOR>_SP`. A sensor-day
held as NRT in `core.hotspot_slice` is due for replacement once the sensor is
active for the area on that day and the availability table says the SP source
covers it. This module holds all the SQL for that question; the orchestration
layer and the CLI only call it.
"""

from datetime import date
from typing import Any, Final

import psycopg

from fire_exposure.sources import firms

SP_CATCHUP_MAX_DATES: Final = 60
OVERDUE_MONTHS: Final = 7


def _nrt_slices(
    conn: psycopg.Connection[Any],
    area: str,
    *,
    older_than: date | None = None,
) -> list[tuple[str, date]]:
    """NRT slices of the area's sensors as (sensor, utc_date), optionally only
    those more than `OVERDUE_MONTHS` months before `older_than`."""
    areas = firms.load_areas()
    if area not in areas:
        raise ValueError(f"unknown area {area!r}; known: {list(areas)}")
    query = (
        "SELECT sensor, utc_date FROM core.hotspot_slice "
        "WHERE product = 'NRT' AND sensor = ANY(%s)"
    )
    params: list[Any] = [list(areas[area].sensors)]
    if older_than is not None:
        query += " AND utc_date < (%s::date - make_interval(months => %s))"
        params += [older_than, OVERDUE_MONTHS]
    return [(row[0], row[1]) for row in conn.execute(query, params).fetchall()]


def _covered(availability: firms.Availability, sensor: str, day: date) -> bool:
    """True when the sensor's SP source is available for `day`."""
    rng = availability.get(f"{sensor}_SP")
    return rng is not None and rng.first <= day <= rng.last


def _due(
    slices: list[tuple[str, date]], availability: firms.Availability, area: str
) -> list[tuple[date, str]]:
    return sorted(
        (day, sensor)
        for sensor, day in slices
        if sensor in firms.sensors_for(area, day)
        and _covered(availability, sensor, day)
    )


def sp_due_slices(
    conn: psycopg.Connection[Any], availability: firms.Availability, area: str
) -> list[tuple[date, str]]:
    """NRT sensor-days that SP now covers, as (utc_date, sensor), oldest first."""
    return _due(_nrt_slices(conn, area), availability, area)


def sp_due(
    conn: psycopg.Connection[Any], availability: firms.Availability, area: str
) -> list[date]:
    """The distinct dates with at least one slice due for SP, oldest first."""
    return sorted({day for day, _ in sp_due_slices(conn, availability, area)})


def nrt_overdue_count(
    conn: psycopg.Connection[Any],
    availability: firms.Availability,
    area: str,
    today: date,
) -> int:
    """NRT slices older than `OVERDUE_MONTHS` months that SP already covers."""
    slices = _nrt_slices(conn, area, older_than=today)
    return len(_due(slices, availability, area))
