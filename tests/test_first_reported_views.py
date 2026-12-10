"""Characterisation of mart.exposure_first_reported and mart.exposure_latest.

The views group by (utc_date, filter_profile, building_version_id) over
mart.exposure_history_version and filter on neither profile nor building
version. These tests pin that behaviour as it is today, until Jarrod decides
whether to restrict the views. A later restricting migration should flip the
affected assertions deliberately.
"""

import dataclasses
from datetime import date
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


@pytest.mark.db
def test_first_reported_has_a_figure_not_reported_on_the_day(
    conn: psycopg.Connection[Any],
) -> None:
    """Pin current behaviour: first_reported shows a figure not reported on the day.

    This holds until Jarrod decides whether to restrict the views. A later
    restricting migration should flip these assertions deliberately.
    """
    v1, v2 = _across_version_change(conn)
    header = conn.execute(
        "SELECT utc_date, filter_profile, building_version_id, version_no, "
        "computed_at FROM mart.exposure_history_version "
        "WHERE utc_date = %s AND filter_profile = 'default' "
        "ORDER BY computed_at LIMIT 1",
        (DAY,),
    ).fetchone()
    assert header is not None
    on_the_day = conn.execute(
        f"SELECT {FIGURE}, building_version_id FROM mart.exposure_history "  # noqa: S608
        "WHERE utc_date = %s AND filter_profile = 'default' "
        "AND building_version_id = %s AND version_no = %s",
        (DAY, header[2], header[3]),
    ).fetchall()
    assert on_the_day
    assert {r[3] for r in on_the_day} == {v1}

    first = _view_rows(conn, "mart.exposure_first_reported", "default")
    assert {r[0] for r in first} == {v1, v2}
    assert {r[2] for r in first} == {1}
    assert _figure(first, v1) == {r[:3] for r in on_the_day}
    assert _figure(first, v1) != _figure(first, v2)

    later = conn.execute(
        "SELECT count(*) FROM mart.exposure_history WHERE utc_date = %s "
        "AND building_version_id = %s AND computed_at > %s",
        (DAY, v2, header[4]),
    ).fetchone()
    total = conn.execute(
        "SELECT count(*) FROM mart.exposure_history WHERE utc_date = %s "
        "AND building_version_id = %s",
        (DAY, v2),
    ).fetchone()
    assert later is not None and total is not None
    assert total[0] > 0
    assert later[0] == total[0]


@pytest.mark.db
def test_latest_returns_one_set_per_building_version(
    conn: psycopg.Connection[Any],
) -> None:
    """Pin current behaviour: latest is one set per building version, not per date.

    mart.exposure_current, by contrast, returns the newest building version
    only. A later restricting migration should flip the latest assertion.
    """
    v1, v2 = _across_version_change(conn)
    latest = _view_rows(conn, "mart.exposure_latest", "default")
    assert {r[0] for r in latest} == {v1, v2}
    current = conn.execute(
        "SELECT DISTINCT building_version_id FROM mart.exposure_current "
        "WHERE utc_date = %s",
        (DAY,),
    ).fetchall()
    assert [r[0] for r in current] == [v2]


@pytest.mark.db
def test_views_include_every_profile(conn: psycopg.Connection[Any]) -> None:
    """Pin current behaviour: both views return rows for every filter profile."""
    base = load_config()
    alt = dataclasses.replace(base.profiles["default"], name="alt")
    cfg = ExposureConfig(radii_m=base.radii_m, profiles={**base.profiles, "alt": alt})
    fixture = eh.seed_hand_fixture(conn)
    run = eh.start_run(conn)
    compute_exposure(conn, run, DAY, profile="default", config=cfg)
    compute_exposure(conn, run, DAY, profile="alt", config=cfg)
    for view in ("mart.exposure_first_reported", "mart.exposure_latest"):
        rows = _view_rows(conn, view)
        assert {r[1] for r in rows} == {"default", "alt"}
        assert {r[0] for r in rows} == {fixture.version_id}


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
