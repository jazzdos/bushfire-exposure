"""Tests for mart.exposure_first_reported and mart.exposure_latest.

Migration 7301 (approved 2026-12-11) restricts both views to filter profile
default. First reported takes the building version of each date with the
earliest computed_at, at its lowest version_no. Latest takes the newest
building version, ordered as mart.exposure_current orders it, at its highest
version_no. The converted tests below assert that approved behaviour.
"""

import dataclasses
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

import exposure_helpers as eh
from fire_exposure.exposure import ExposureConfig, compute_exposure, load_config

DAY = eh.DAY
FIGURE = "poa_code_2021, radius_m, buildings_exposed"


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def _across_version_change(conn: psycopg.Connection[Any]) -> tuple[int, int]:
    """Compute DAY under v1, load v2, recompute DAY with the default version."""
    fixture = eh.seed_hand_fixture(conn)
    v1 = fixture.version_id
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    v2 = eh.add_building_version(conn, date(2026, 11, 2))
    eh.add_building(conn, v2, 1, eh.point(eh.X0 + 500, eh.Y0), eh.MB_6001)
    eh.mark_loaded(conn, v2)
    result = compute_exposure(conn, run, DAY)
    assert result.history_version_no == 1
    return v1, v2


def _view_rows(
    conn: psycopg.Connection[Any], view: str, profile: str | None = None
) -> list[tuple[Any, ...]]:
    """Return (building_version_id, filter_profile, version_no, figure) rows."""
    where = "utc_date = %s"
    params: list[Any] = [DAY]
    if profile is not None:
        where += " AND filter_profile = %s"
        params.append(profile)
    return conn.execute(
        "SELECT building_version_id, filter_profile, version_no, "  # noqa: S608
        f"poa_code_2021, radius_m, buildings_exposed FROM {view} WHERE {where} "
        "ORDER BY building_version_id, filter_profile, poa_code_2021, radius_m",
        params,
    ).fetchall()


def _figure(rows: list[tuple[Any, ...]], version_id: int) -> set[tuple[Any, ...]]:
    return {r[3:] for r in rows if r[0] == version_id}


def _on_the_day(
    conn: psycopg.Connection[Any],
) -> tuple[int, set[tuple[Any, ...]]]:
    """Return the building version and figure of the earliest default header."""
    header = conn.execute(
        "SELECT building_version_id, version_no FROM mart.exposure_history_version "
        "WHERE utc_date = %s AND filter_profile = 'default' "
        "ORDER BY computed_at LIMIT 1",
        (DAY,),
    ).fetchone()
    assert header is not None
    rows = conn.execute(
        f"SELECT {FIGURE} FROM mart.exposure_history "  # noqa: S608
        "WHERE utc_date = %s AND filter_profile = 'default' "
        "AND building_version_id = %s AND version_no = %s",
        (DAY, header[0], header[1]),
    ).fetchall()
    assert rows
    return header[0], set(rows)


@pytest.mark.db
def test_first_reported_is_the_figure_reported_on_the_day(
    conn: psycopg.Connection[Any],
) -> None:
    """After a building version change, first_reported is still the on-the-day figure.

    Migration 7301 (approved 2026-12-11) keeps only the building version of the
    header with the earliest computed_at, at its version_no 1.
    """
    v1, v2 = _across_version_change(conn)
    version, on_the_day = _on_the_day(conn)
    assert version == v1

    first = _view_rows(conn, "mart.exposure_first_reported")
    assert {r[0] for r in first} == {v1}
    assert {r[1] for r in first} == {"default"}
    assert {r[2] for r in first} == {1}
    assert _figure(first, v1) == on_the_day
    assert _figure(first, v1) != _figure(
        _view_rows(conn, "mart.exposure_history", "default"), v2
    )


@pytest.mark.db
def test_latest_returns_only_the_newest_building_version(
    conn: psycopg.Connection[Any],
) -> None:
    """Latest returns the newest building version only, as exposure_current does.

    Migration 7301 (approved 2026-12-11) orders building versions by
    extract_date then version_id, as mart.exposure_current does.
    """
    v1, v2 = _across_version_change(conn)
    latest = _view_rows(conn, "mart.exposure_latest")
    assert {r[0] for r in latest} == {v2}
    current = conn.execute(
        f"SELECT {FIGURE} FROM mart.exposure_current WHERE utc_date = %s", (DAY,)
    ).fetchall()
    assert current
    assert _figure(latest, v2) == set(current)


@pytest.mark.db
def test_views_return_only_profile_default(conn: psycopg.Connection[Any]) -> None:
    """Both views return filter profile default only, though history holds alt too.

    Migration 7301 (approved 2026-12-11) restricts both views to default.
    """
    base = load_config()
    alt = dataclasses.replace(base.profiles["default"], name="alt")
    cfg = ExposureConfig(radii_m=base.radii_m, profiles={**base.profiles, "alt": alt})
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, profile="default", config=cfg)
    compute_exposure(conn, run, DAY, profile="alt", config=cfg)
    held = conn.execute(
        "SELECT DISTINCT filter_profile FROM mart.exposure_history"
    ).fetchall()
    assert {r[0] for r in held} == {"default", "alt"}
    for view in ("mart.exposure_first_reported", "mart.exposure_latest"):
        rows = _view_rows(conn, view)
        assert rows
        assert {r[1] for r in rows} == {"default"}
        assert {r[0] for r in rows} == {fixture.version_id}


def _change_to_sp(conn: psycopg.Connection[Any], fixture: eh.HandFixture) -> None:
    """Replace the NRT slice with SP data that moves one hotspot.

    Copied from tests/test_exposure_history.py.
    """
    conn.execute(
        "DELETE FROM core.hotspot WHERE hotspot_id = %s", (fixture.hotspots["H2"],)
    )
    conn.execute(
        "UPDATE core.hotspot_slice SET product = 'SP', source = 'VIIRS_NOAA20_SP' "
        "WHERE sensor = 'VIIRS_NOAA20'"
    )
    eh.add_hotspot(conn, "H4", eh.X0 + 500, eh.Y0, product="SP", sensor="VIIRS_NOAA20")


@pytest.mark.db
def test_latest_matches_current_for_each_date(conn: psycopg.Connection[Any]) -> None:
    """For every date exposure_current returns, latest returns the same rows."""
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    v2 = eh.add_building_version(conn, date(2026, 11, 2))
    eh.add_building(conn, v2, 1, eh.point(eh.X0 + 500, eh.Y0), eh.MB_6001)
    eh.mark_loaded(conn, v2)
    compute_exposure(conn, run, DAY)
    _change_to_sp(conn, fixture)
    changed = compute_exposure(conn, run, DAY)
    assert changed.history_version_no == 2
    next_day = DAY + timedelta(days=1)
    eh.add_hotspot(conn, "H5", eh.X0, eh.Y0, day=next_day)
    compute_exposure(conn, run, next_day)

    columns = "utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots"
    current = conn.execute(
        f"SELECT {columns} FROM mart.exposure_current"  # noqa: S608
    ).fetchall()
    assert {r[0] for r in current} == {DAY, next_day}
    latest = conn.execute(
        f"SELECT {columns} FROM mart.exposure_latest"  # noqa: S608
    ).fetchall()
    assert sorted(latest) == sorted(current)


@pytest.mark.db
def test_first_reported_orders_by_computed_at(conn: psycopg.Connection[Any]) -> None:
    """A date first computed under the newer version reports that version.

    The newer version is computed first and the older one second, so the
    earliest computed_at differs from the lowest version_id.
    """
    fixture = eh.seed_hand_fixture(conn)
    v1 = fixture.version_id
    v2 = eh.add_building_version(conn, date(2026, 11, 2))
    eh.add_building(conn, v2, 1, eh.point(eh.X0 + 500, eh.Y0), eh.MB_6001)
    eh.mark_loaded(conn, v2)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, building_version_id=v2)
    compute_exposure(conn, run, DAY, building_version_id=v1)
    first = _view_rows(conn, "mart.exposure_first_reported")
    assert {r[0] for r in first} == {v2}
    assert {r[2] for r in first} == {1}


@pytest.mark.db
def test_single_building_version_views_agree(conn: psycopg.Connection[Any]) -> None:
    """With one building version and one compute, both views return the same rows."""
    eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY)
    first = _view_rows(conn, "mart.exposure_first_reported")
    latest = _view_rows(conn, "mart.exposure_latest")
    assert first
    assert first == latest


def test_walkthrough_has_required_headings_in_order() -> None:
    path = (
        Path(__file__).resolve().parents[1]
        / "docs"
        / "walkthroughs"
        / "73-first-reported-views.md"
    )
    text = path.read_text(encoding="utf-8")
    assert "\u2014" not in text
    headings = [line for line in text.splitlines() if line.startswith("## ")]
    wanted = [
        "## What changed",
        "## Why",
        "## How to check",
        "## Likely questions",
    ]
    for heading in wanted:
        assert headings.count(heading) == 1
    positions = [headings.index(heading) for heading in wanted]
    assert positions == sorted(positions)
