"""Tests that the hotspot loader analyzes core.hotspot after each slice commits."""

import hashlib
import json
import logging
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from typing import Any, Final

import psycopg
import pytest
from psycopg.pq import TransactionStatus

import exposure_helpers as eh
from fire_exposure import exposure
from fire_exposure.load import hotspots
from fire_exposure.load.hotspots import SliceMeta, replace_slice
from fire_exposure.sources.firms_parse import Hotspot, hotspot_id

SENSOR: Final = "VIIRS_NOAA20"
OLD_DAYS: Final = (date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3))
NEW_DAY: Final = date(2026, 1, 10)
OLD_HOTSPOTS: Final = 1_000
NEW_HOTSPOTS: Final = 10_000
HOTSPOT_GIST: Final = "hotspot_geom_gist"
MAX_PLAN_CHARS: Final = 6_000

type Recorded = list[tuple[str, TransactionStatus]]


def meta(tag: str) -> SliceMeta:
    return SliceMeta(
        product="NRT",
        source="VIIRS_NOAA20_NRT",
        version="2.0NRT",
        sha256=hashlib.sha256(tag.encode()).hexdigest(),
    )


def make_rows(
    conn: psycopg.Connection[Any], day: date, count: int, seed_m: float
) -> list[Hotspot]:
    """Build `count` hotspots on `day`, on an 800 m grid over the buildings."""
    positions = conn.execute(
        "SELECT ST_X(g), ST_Y(g) FROM (SELECT ST_Transform(ST_SetSRID("
        "ST_MakePoint(%s + (i %% 50) * 800.0 + %s, %s + (i / 50) * 800.0), 9473), "
        "4326) g FROM generate_series(0, %s - 1) i) t",
        (eh.X0, seed_m, eh.Y0, count),
    ).fetchall()
    acquired_at = datetime(day.year, day.month, day.day, 5, 30, tzinfo=UTC)
    return [
        Hotspot(
            lon=lon,
            lat=lat,
            acquired_at=acquired_at,
            instrument="VIIRS",
            satellite="N",
            confidence_pct=50.0,
            confidence_raw="n",
            frp=10.0,
            scan=0.4,
            track=0.4,
            daynight="D",
            version="2.0NRT",
            type=None,
            bright_ti4=330.0,
            bright_ti5=300.0,
            brightness=None,
            bright_t31=None,
            hotspot_id=hotspot_id(
                lon=lon,
                lat=lat,
                acquired_at=acquired_at,
                instrument="VIIRS",
                satellite="N",
            ),
        )
        for lon, lat in positions
    ]


def load_day(
    conn: psycopg.Connection[Any], day: date, count: int, seed_m: float
) -> None:
    rows = make_rows(conn, day, count, seed_m)
    replace_slice(conn, SENSOR, day, meta(f"{day}:{count}:{seed_m}"), rows)


def build_fixture(dsn: str) -> tuple[psycopg.Connection[Any], int]:
    """Load buildings and old dates with statistics, then a new date without."""
    conn = eh.migrated(dsn)
    # Autovacuum must not analyze the table behind the test's back. The database
    # is disposable, so the setting is never restored.
    conn.execute("ALTER TABLE core.hotspot SET (autovacuum_enabled = false)")
    eh.add_standard_mesh_blocks(conn)
    version = eh.add_building_version(conn, date(2026, 11, 1))
    conn.execute(
        "INSERT INTO ref.building (version_id, osm_type, osm_id, building, geom, "
        "mb_code_2021) SELECT %s, 'n', i, 'yes', ST_SetSRID(ST_MakePoint("
        "%s + (i %% 400) * 100.0, %s + (i / 400) * 100.0), 9473), %s "
        "FROM generate_series(1, 20000) i",
        (version, eh.X0, eh.Y0, eh.MB_6001),
    )
    eh.mark_loaded(conn, version)
    for seed_m, day in enumerate(OLD_DAYS):
        load_day(conn, day, OLD_HOTSPOTS, float(seed_m))
    # The old dates need statistics so that the unfixed code differs from the
    # fixed code only in the new date.
    for table in (
        "core.hotspot",
        "ref.building",
        "ref.mesh_block",
        "ref.static_heat_source",
    ):
        conn.execute(f"ANALYZE {table}")  # type: ignore[arg-type]  # fixed table names
    load_day(conn, NEW_DAY, NEW_HOTSPOTS, 7.0)
    return conn, version


def explain_plan(conn: psycopg.Connection[Any], version: int) -> list[dict[str, Any]]:
    """EXPLAIN the exposure transform for NEW_DAY with compute_exposure's params."""
    config = exposure.load_config()
    profile = config.profiles["default"]
    params = {
        "utc_date": NEW_DAY,
        "building_version_id": version,
        "radii": list(config.radii_m),
        "viirs_confidence": list(profile.viirs_confidence),
        "modis_min_confidence_pct": profile.modis_min_confidence_pct,
        "sp_excluded_types": list(profile.sp_excluded_types),
        "apply_static_mask": profile.apply_static_mask,
    }
    row = conn.execute(
        "EXPLAIN (FORMAT JSON) " + exposure.TRANSFORM_PATH.read_text(),  # type: ignore[arg-type]  # file text
        params,
    ).fetchone()
    assert row is not None
    plan: list[dict[str, Any]] = row[0]
    return plan


def probes_hotspot_gist_under_semi_join(
    node: dict[str, Any], ancestors: Sequence[dict[str, Any]] = ()
) -> bool:
    """Return True when a Semi join has the hotspot gist index scan below it.

    That identifies the `exposed` CTE by structure; the other CTEs reach
    core.hotspot through hotspot_sensor_utc_date_idx.
    """
    if (
        node.get("Node Type") == "Index Scan"
        and node.get("Index Name") == HOTSPOT_GIST
        and any(ancestor.get("Join Type") == "Semi" for ancestor in ancestors)
    ):
        return True
    chain = (*ancestors, node)
    return any(
        probes_hotspot_gist_under_semi_join(child, chain)
        for child in node.get("Plans", [])
    )


def plan_uses_gist(plan: list[dict[str, Any]]) -> tuple[bool, str]:
    """Return whether the plan probes the gist index, and the plan as text."""
    found = probes_hotspot_gist_under_semi_join(plan[0]["Plan"])
    text = json.dumps(plan, indent=1)
    if len(text) > MAX_PLAN_CHARS:
        text = text[:MAX_PLAN_CHARS] + "\n... (truncated)"
    return found, text


@pytest.mark.db
def test_exposure_plan_for_new_date_uses_hotspot_geom_gist(db_dsn: str) -> None:
    conn, version = build_fixture(db_dsn)
    found, text = plan_uses_gist(explain_plan(conn, version))
    assert found, f"no hotspot_geom_gist probe under a Semi join:\n{text}"


@pytest.mark.db
def test_fixture_without_analyze_shows_the_slow_plan(
    db_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(hotspots, "analyze_hotspots", lambda conn: None)
    conn, version = build_fixture(db_dsn)
    found, text = plan_uses_gist(explain_plan(conn, version))
    assert not found, f"unexpected hotspot_geom_gist probe:\n{text}"


def record_analyze(
    conn: psycopg.Connection[Any],
    *,
    raises: Callable[[], Exception] | None = None,
) -> Recorded:
    """Wrap conn.execute to record ANALYZE core.hotspot statements."""
    recorded: Recorded = []
    original = conn.execute

    def execute(query: Any, *args: Any, **kwargs: Any) -> Any:
        if isinstance(query, str) and query.startswith("ANALYZE core.hotspot"):
            recorded.append((query, conn.info.transaction_status))
            if raises is not None:
                raise raises()
        return original(query, *args, **kwargs)

    conn.execute = execute  # type: ignore[method-assign,assignment]  # test spy
    return recorded


def count_hotspot_stats(conn: psycopg.Connection[Any]) -> int:
    row = conn.execute(
        "SELECT count(*) FROM pg_stats WHERE schemaname = 'core' "
        "AND tablename = 'hotspot'"
    ).fetchone()
    assert row is not None
    count: int = row[0]
    return count


@pytest.mark.db
def test_analyze_runs_after_the_slice_commits(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    # Autovacuum must not create the statistics the assertion looks for.
    conn.execute("ALTER TABLE core.hotspot SET (autovacuum_enabled = false)")
    recorded = record_analyze(conn)
    rows = make_rows(conn, NEW_DAY, 50, 0.0)
    replace_slice(conn, SENSOR, NEW_DAY, meta("small"), rows)
    assert len(recorded) == 1
    assert recorded[0][1] == TransactionStatus.IDLE
    assert count_hotspot_stats(conn) > 0


@pytest.mark.db
def test_analyze_runs_for_unchanged_and_empty_slices(db_dsn: str) -> None:
    conn = eh.migrated(db_dsn)
    recorded = record_analyze(conn)
    rows = make_rows(conn, NEW_DAY, 20, 0.0)
    created = replace_slice(conn, SENSOR, NEW_DAY, meta("body"), rows)
    assert created.action == "created"
    assert len(recorded) == 1
    again = replace_slice(conn, SENSOR, NEW_DAY, meta("body"), rows)
    assert again.action == "unchanged"
    assert len(recorded) == 2
    emptied = replace_slice(conn, SENSOR, NEW_DAY, meta("empty"), [], allow_empty=True)
    assert emptied.row_count == 0
    assert len(recorded) == 3


@pytest.mark.db
def test_analyze_failure_is_logged_not_raised(
    db_dsn: str, caplog: pytest.LogCaptureFixture
) -> None:
    conn = eh.migrated(db_dsn)
    recorded = record_analyze(
        conn, raises=lambda: psycopg.errors.InsufficientPrivilege("denied")
    )
    rows = make_rows(conn, NEW_DAY, 20, 0.0)
    with caplog.at_level(logging.WARNING, logger="fire_exposure.load.hotspots"):
        result = replace_slice(conn, SENSOR, NEW_DAY, meta("denied"), rows)
    assert len(recorded) == 1
    assert result.row_count == 20
    with psycopg.connect(db_dsn) as other:
        slices = other.execute(
            "SELECT row_count FROM core.hotspot_slice WHERE utc_date = %s", (NEW_DAY,)
        ).fetchall()
        hotspot_count = other.execute("SELECT count(*) FROM core.hotspot").fetchone()
    assert slices == [(20,)]
    assert hotspot_count == (20,)
    assert any(
        record.name == "fire_exposure.load.hotspots"
        and record.levelno == logging.WARNING
        and "ANALYZE" in record.getMessage()
        for record in caplog.records
    )
