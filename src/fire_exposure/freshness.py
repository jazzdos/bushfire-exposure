"""Hotspot freshness: how old the newest detection in `core.hotspot` is."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import psycopg

FRESHNESS_LIMIT = timedelta(hours=36)


def newest_hotspot(conn: psycopg.Connection[Any]) -> datetime | None:
    """The latest `acquired_at` in `core.hotspot`, or None when it is empty."""
    row = conn.execute("SELECT max(acquired_at) FROM core.hotspot").fetchone()
    return None if row is None else row[0]


@dataclass(frozen=True)
class FreshnessResult:
    """The newest detection, its age at `now`, the limit and the verdict."""

    newest: datetime | None
    age: timedelta | None
    limit: timedelta
    fresh: bool


def check_freshness(conn: psycopg.Connection[Any], now: datetime) -> FreshnessResult:
    """Judge the newest detection overall, not any one partition.

    Fresh means the newest `acquired_at` is strictly under `FRESHNESS_LIMIT`
    old at `now`. An empty table has no newest value and is not fresh.
    """
    newest = newest_hotspot(conn)
    if newest is None:
        return FreshnessResult(None, None, FRESHNESS_LIMIT, False)
    age = now - newest
    return FreshnessResult(newest, age, FRESHNESS_LIMIT, age < FRESHNESS_LIMIT)
