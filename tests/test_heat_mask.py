"""Tests for the static heat-source mask build (S28)."""

import hashlib
import re
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import psycopg
import pytest

import exposure_helpers as eh
from fire_exposure import heat_mask
from fire_exposure.exposure import PROFILES_PATH, compute_exposure, load_config
from fire_exposure.heat_mask import (
    HeatMaskConfig,
    HeatMaskConfigError,
    build_heat_mask,
    load_heat_mask_config,
    mask_checksum,
)

X0, Y0 = eh.X0, eh.Y0
EMPTY_SHA = hashlib.sha256(b"").hexdigest()
CELLS_SQL = Path(heat_mask.__file__).parent / "sql" / "transforms"
CELLS_SQL = CELLS_SQL / "static_heat_cells.sql"
CELL_COLUMNS = (
    "cell_id, ix, iy, total_days, sp_type2, max_days, window_start, window_days, "
    "window_months, masked, reason"
)


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def cell_x(k: int) -> float:
    """Centre x of test cell k, well inside its own 1 km cell."""
    return X0 + 500 + k * 5000


def cell_id(k: int) -> str:
    return f"{int((cell_x(k) - 500) // 1000)}_{int((Y0 + 500) // 1000)}"


def seed(
    conn: psycopg.Connection[Any],
    k: int,
    days: list[date],
    *,
    per_day: int = 1,
    product: str = "NRT",
    type_: int | None = None,
) -> None:
    for day in days:
        for n in range(per_day):
            eh.add_hotspot(
                conn,
                f"c{k}-{day}-{product}-{type_}-{n}",
                cell_x(k) + n * 10,
                Y0 + 500,
                day=day,
                product=product,
                type_=type_,
            )


def span(start: date, count: int) -> list[date]:
    return [start + timedelta(days=i) for i in range(count)]


def four_months() -> list[date]:
    """Days 1 to 5 of January to April 2026: 20 days in 4 calendar months."""
    return [date(2026, m, d) for m in range(1, 5) for d in range(1, 6)]


def table(conn: psycopg.Connection[Any]) -> list[tuple[str, str]]:
    rows = conn.execute(
        "SELECT cell_id, reason FROM ref.static_heat_source ORDER BY cell_id"
    ).fetchall()
    return [(r[0], r[1]) for r in rows]


def run_cells(
    conn: psycopg.Connection[Any],
    *,
    cell_filter: list[str] | None = None,
    min_days: int = 16,
    min_months: int = 3,
) -> list[dict[str, Any]]:
    cur = conn.execute(
        f"SELECT * FROM (\n{CELLS_SQL.read_text()}\n) q ORDER BY cell_id",
        {
            "cell_size_m": heat_mask.CELL_SIZE_M,
            "window_days": heat_mask.WINDOW_DAYS,
            "min_days": min_days,
            "min_months": min_months,
            "cell_filter": cell_filter,
        },
    )
    names = [d.name for d in cur.description or []]
    return [dict(zip(names, row, strict=True)) for row in cur.fetchall()]


@pytest.mark.db
def test_frequent_cell_is_masked(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, four_months())
    result = build_heat_mask(conn)
    assert table(conn) == [
        (cell_id(0), "days=20 months=4 window_start=2026-01-01 sp_type2=0")
    ]
    assert result.cells == 1
    assert (result.min_days, result.min_months) == (16, 3)
    geom = conn.execute("SELECT ST_AsText(geom) FROM ref.static_heat_source").fetchone()
    assert geom is not None
    x = int(cell_x(0) - 500)
    y = int(Y0)
    assert geom[0] == (
        f"POLYGON(({x} {y},{x} {y + 1000},{x + 1000} {y + 1000},"
        f"{x + 1000} {y},{x} {y}))"
    )


@pytest.mark.db
def test_cells_below_the_rule_are_not_masked(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, span(date(2026, 1, 20), 20))  # 2 months only
    seed(conn, 1, [date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)])
    seed(conn, 2, [date(2026, 1, 5)], product="SP", type_=2)
    seed(conn, 3, span(date(2024, 3, 1), 8) + span(date(2025, 6, 1), 8))
    build_heat_mask(conn)
    assert table(conn) == []


@pytest.mark.db
def test_distinct_days_not_detections(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, span(date(2026, 1, 1), 10), per_day=4)
    assert conn.execute("SELECT count(*) FROM core.hotspot").fetchone() == (40,)
    build_heat_mask(conn)
    assert table(conn) == []


@pytest.mark.db
def test_type_2_is_reason_only(conn: psycopg.Connection[Any]) -> None:
    days = four_months()
    seed(conn, 0, days[:17])
    seed(conn, 0, days[17:], product="SP", type_=2)
    seed(
        conn,
        1,
        [date(2026, 1, 5), date(2026, 2, 5), date(2026, 3, 5)],
        type_=2,
        product="SP",
    )
    build_heat_mask(conn)
    assert table(conn) == [
        (cell_id(0), "days=20 months=4 window_start=2026-01-01 sp_type2=3")
    ]


@pytest.mark.db
def test_nrt_and_sp_both_count(conn: psycopg.Connection[Any]) -> None:
    days = four_months()
    seed(conn, 0, days[0::2])
    seed(conn, 0, days[1::2], product="SP", type_=0)
    build_heat_mask(conn)
    assert [c for c, _ in table(conn)] == [cell_id(0)]


@pytest.mark.db
def test_mask_excludes_hotspots_under_default_profile(
    conn: psycopg.Connection[Any],
) -> None:
    masked_x, control_x = cell_x(0), cell_x(3)  # 15 km apart
    seed(conn, 0, four_months())
    build_heat_mask(conn)
    eh.add_standard_mesh_blocks(conn)
    v = eh.add_building_version(conn, date(2026, 11, 1))
    eh.add_building(conn, v, 1, eh.point(masked_x + 100, Y0 + 500), eh.MB_6001)
    eh.add_building(conn, v, 2, eh.point(control_x + 100, Y0 + 500), eh.MB_6002)
    eh.mark_loaded(conn, v)
    eh.add_hotspot(conn, "in-mask", masked_x, Y0 + 500, day=eh.DAY)
    run = eh.start_run(conn)
    compute_exposure(conn, run, eh.DAY)
    assert eh.mart_rows(conn) == []
    eh.add_hotspot(conn, "control", control_x, Y0 + 500, day=eh.DAY)
    compute_exposure(conn, run, eh.DAY)
    assert eh.mart_rows(conn) == [("6002", r, 1, 1) for r in eh.RADII]


@pytest.mark.db
def test_build_is_deterministic(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, four_months())
    seed(
        conn,
        1,
        span(date(2026, 1, 1), 30)
        + span(date(2026, 3, 1), 30)
        + span(date(2026, 5, 1), 30),
    )
    first = build_heat_mask(conn)
    cells = table(conn)
    second = build_heat_mask(conn)
    assert second.checksum == first.checksum
    assert table(conn) == cells
    assert mask_checksum(conn) == (first.checksum, 2)


@pytest.mark.db
def test_empty_history(conn: psycopg.Connection[Any]) -> None:
    result = build_heat_mask(conn)
    assert result.cells == 0
    assert result.checksum == EMPTY_SHA
    assert table(conn) == []
    assert mask_checksum(conn) == (EMPTY_SHA, 0)


@pytest.mark.db
def test_rebuild_replaces_rows(conn: psycopg.Connection[Any]) -> None:
    eh.add_mask_cell(conn, "stale", 0, 0, 1000, 1000)
    seed(conn, 0, four_months())
    build_heat_mask(conn)
    assert [c for c, _ in table(conn)] == [cell_id(0)]


@pytest.mark.db
def test_thresholds_come_from_config(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, [date(2026, 1, 5), date(2026, 1, 6)])
    build_heat_mask(conn)
    assert table(conn) == []
    result = build_heat_mask(conn, config=HeatMaskConfig(min_days=2, min_months=1))
    assert [c for c, _ in table(conn)] == [cell_id(0)]
    assert (result.min_days, result.min_months) == (2, 1)


@pytest.mark.db
def test_run_counts_record_the_build(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, four_months())
    run = eh.start_run(conn)
    result = build_heat_mask(conn, run)
    expected = {
        "cells": 1,
        "checksum": result.checksum,
        "min_days": 16,
        "min_months": 3,
    }
    assert run.counts["static_heat_source"] == expected
    assert eh.stored_counts(conn, run.run_id)["static_heat_source"] == expected


@pytest.mark.db
def test_needs_autocommit_connection_outside_a_transaction(
    conn: psycopg.Connection[Any],
) -> None:
    with conn.transaction(), pytest.raises(RuntimeError, match="not in a transaction"):
        build_heat_mask(conn)
    conn.autocommit = False
    try:
        with pytest.raises(RuntimeError, match="autocommit"):
            build_heat_mask(conn)
    finally:
        conn.autocommit = True


@pytest.mark.db
def test_cell_filter_shows_sub_threshold_cells(conn: psycopg.Connection[Any]) -> None:
    seed(conn, 0, four_months())
    seed(conn, 1, span(date(2026, 1, 1), 5))
    by_default = run_cells(conn)
    assert [r["cell_id"] for r in by_default] == [cell_id(0)]
    assert by_default[0]["masked"] is True
    assert by_default[0]["total_days"] == 20
    named = run_cells(conn, cell_filter=[cell_id(1)])
    assert len(named) == 1
    row = named[0]
    assert row["cell_id"] == cell_id(1)
    assert row["masked"] is False
    assert row["total_days"] == 5
    assert row["max_days"] == 5
    assert row["window_days"] == 5
    assert row["window_months"] == 1
    assert row["window_start"] == date(2026, 1, 1)
    assert row["sp_type2"] == 0
    assert list(row) == [c.strip() for c in CELL_COLUMNS.split(",")]


@pytest.mark.db
def test_max_days_is_the_best_window(conn: psycopg.Connection[Any]) -> None:
    far = span(date(2024, 3, 1), 8) + span(date(2025, 6, 1), 8)
    seed(conn, 0, far)
    (row,) = run_cells(conn, cell_filter=[cell_id(0)])
    assert row["total_days"] == 16
    assert row["max_days"] == 8
    assert row["masked"] is False


def test_packaged_config() -> None:
    assert load_heat_mask_config() == HeatMaskConfig(min_days=16, min_months=3)
    assert load_heat_mask_config(PROFILES_PATH).min_months == 3


def test_exposure_config_ignores_the_heat_mask_table() -> None:
    assert set(load_config().profiles) == {"default"}


@pytest.mark.parametrize(
    "text",
    [
        "[other]\nx = 1\n",
        "[heat_mask]\nmin_days = 16\n",
        "[heat_mask]\nmin_days = 16\nmin_months = 3\nextra = 1\n",
        '[heat_mask]\nmin_days = "16"\nmin_months = 3\n',
        "[heat_mask]\nmin_days = true\nmin_months = 3\n",
        "[heat_mask]\nmin_days = 16.0\nmin_months = 3\n",
        "[heat_mask]\nmin_days = 0\nmin_months = 3\n",
        "[heat_mask]\nmin_days = -1\nmin_months = 3\n",
        "[heat_mask]\nmin_days = 16\nmin_months = 0\n",
        "[heat_mask]\nmin_days = 16\nmin_months = 14\n",
        "heat_mask = 3\n",
    ],
)
def test_bad_config_is_rejected(tmp_path: Path, text: str) -> None:
    path = tmp_path / "profiles.toml"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(HeatMaskConfigError):
        load_heat_mask_config(path)


def test_config_error_is_a_value_error() -> None:
    assert issubclass(HeatMaskConfigError, ValueError)


def test_sql_has_no_stray_percent_sign() -> None:
    text = CELLS_SQL.read_text()
    stripped = re.sub(r"%\(\w+\)s", "", text)
    assert "%" not in stripped


def test_lock_namespace_differs_from_the_date_lock() -> None:
    from fire_exposure.load.hotspots import DATE_LOCK_NAMESPACE

    assert heat_mask.LOCK_NAMESPACE != DATE_LOCK_NAMESPACE
