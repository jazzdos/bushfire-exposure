"""The exposure transform probes the building GiST index whatever the statistics."""

from datetime import date
from typing import Any, Final

import psycopg
import pytest

import exposure_helpers as eh
import exposure_plan_helpers as ph
from fire_exposure.load import hotspots

NEW_DAY: Final = date(2026, 1, 10)
BUILDINGS: Final = 20_000
OLD_HOTSPOTS: Final = 1_000
UNDERESTIMATED_NEW_HOTSPOTS: Final = 500
DENSE_NEW_HOTSPOTS: Final = 10_000


def fixture_with_old_dates(
    dsn: str, old_dates: int
) -> tuple[psycopg.Connection[Any], int]:
    """Buildings and `old_dates` analyzed hotspot dates; return the version id."""
    conn = eh.migrated(dsn)
    # Autovacuum must not change the statistics behind the test's back. The
    # database is disposable, so the setting is never restored.
    conn.execute("ALTER TABLE core.hotspot SET (autovacuum_enabled = false)")
    eh.add_standard_mesh_blocks(conn)
    version = ph.add_grid_buildings(conn, BUILDINGS)
    for index in range(old_dates):
        ph.load_day(conn, date(2025, 1, 1 + index), OLD_HOTSPOTS, float(index))
    ph.analyze_inputs(conn)
    return conn, version


def assert_probes_building_gist(
    conn: psycopg.Connection[Any], plan: dict[str, Any], version: int
) -> None:
    text = ph.plan_text(plan)
    assert ph.probes_index(plan, ph.building_gist_indexes(conn, version)), text
    assert ph.unindexed_dwithin_joins(plan) == [], text
    assert f"building_v{version}" not in ph.seq_scanned_relations(plan), text


@pytest.mark.db
@pytest.mark.parametrize("old_dates", [3, 10], ids=["3-old-dates", "10-old-dates"])
def test_exposure_plan_with_underestimated_filter_probes_building_gist(
    db_dsn: str, old_dates: int
) -> None:
    conn, version = fixture_with_old_dates(db_dsn, old_dates)
    ph.load_day(conn, NEW_DAY, UNDERESTIMATED_NEW_HOTSPOTS, 7.0)
    ph.analyze_inputs(conn)
    # Preconditions: the date has fresh statistics, and the passing filter is
    # still underestimated, because the instrument and confidence expressions
    # get default selectivity.
    assert ph.estimated_date_rows(conn, NEW_DAY) >= UNDERESTIMATED_NEW_HOTSPOTS / 2
    passing_estimate = ph.estimated_passing_rows(conn, NEW_DAY, version)
    assert passing_estimate <= UNDERESTIMATED_NEW_HOTSPOTS / 50
    plan = ph.explain_exposure(conn, NEW_DAY, version)
    assert_probes_building_gist(conn, plan, version)


@pytest.mark.db
@pytest.mark.parametrize("is_analyzed", [True, False], ids=["analyzed", "not-analyzed"])
def test_exposure_plan_for_new_date_probes_building_gist_with_or_without_analyze(
    db_dsn: str, monkeypatch: pytest.MonkeyPatch, is_analyzed: bool
) -> None:
    conn, version = fixture_with_old_dates(db_dsn, 3)
    if not is_analyzed:
        monkeypatch.setattr(hotspots, "analyze_hotspots", lambda conn: None)
    ph.load_day(conn, NEW_DAY, DENSE_NEW_HOTSPOTS, 7.0)
    plan = ph.explain_exposure(conn, NEW_DAY, version)
    assert_probes_building_gist(conn, plan, version)


@pytest.mark.db
def test_exposure_plan_joins_mesh_block_outside_nearby(db_dsn: str) -> None:
    conn, version = fixture_with_old_dates(db_dsn, 3)
    ph.load_day(conn, NEW_DAY, UNDERESTIMATED_NEW_HOTSPOTS, 7.0)
    ph.analyze_inputs(conn)
    plan = ph.explain_exposure(conn, NEW_DAY, version)
    nearby = ph.cte_plan(plan, "nearby")
    text = ph.plan_text(nearby)
    assert ph.probes_index(nearby, ph.building_gist_indexes(conn, version)), text
    assert "mesh_block" not in ph.scanned_relations(nearby), text
    assert "mesh_block" in ph.scanned_relations(plan), ph.plan_text(plan)


# A sort carrying a mesh block geometry or the dissolved buffer spills on dense dates.
@pytest.mark.db
def test_exposure_plan_sorts_no_geometry_for_the_dwellings_sum(db_dsn: str) -> None:
    conn, version = fixture_with_old_dates(db_dsn, 3)
    ph.load_day(conn, NEW_DAY, UNDERESTIMATED_NEW_HOTSPOTS, 7.0)
    ph.analyze_inputs(conn)
    plan = ph.explain_exposure(conn, NEW_DAY, version, verbose=True)
    text = ph.plan_text(plan)
    # Precondition: the ordered dwellings sum still sorts its rows by mesh block code.
    assert ph.sorts_keyed_on(plan, "mb_code_2021"), text
    carried = sorted(
        {
            output
            for column in ("poa_code_2021", "mb_code_2021")
            for node in ph.sorts_keyed_on(plan, column)
            for output in ph.geometry_outputs(node)
        }
    )
    assert carried == [], text
