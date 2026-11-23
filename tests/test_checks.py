"""Tests for the SQL data checks: config loading, exit codes and each check."""

from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import psycopg
import pytest
from typer.testing import CliRunner

import exposure_helpers as eh
from fire_exposure.checks import (
    ADVISORY,
    BLOCKING,
    EXIT_ADVISORY,
    EXIT_BLOCKING,
    EXIT_OK,
    Check,
    CheckResult,
    ChecksConfigError,
    exit_code,
    load_checks,
    run_check,
    run_checks,
)
from fire_exposure.cli import build_app
from fire_exposure.exposure import compute_exposure

DAY = eh.DAY
PREV = DAY - timedelta(days=1)

EXPECTED = {
    "srid_not_9473": (BLOCKING, {}),
    "buildings_exposed_above_poa_buildings": (BLOCKING, {}),
    "nrt_slice_after_sp_fetch": (ADVISORY, {}),
    "hotspot_count_above_p99": (
        ADVISORY,
        {"percentile": 0.99, "min_history_days": 30},
    ),
    "exposure_change_vs_previous_date": (
        ADVISORY,
        {"min_ratio": 10, "min_abs_change": 500, "min_base": 50},
    ),
    "low_buildings_per_dwelling": (ADVISORY, {"min_ratio": 0.1, "min_dwellings": 250}),
}


@pytest.fixture
def conn(db_dsn: str) -> Any:
    c = eh.migrated(db_dsn)
    try:
        yield c
    finally:
        c.close()


def _check(name: str) -> Check:
    return next(c for c in load_checks() if c.name == name)


def _run(conn: psycopg.Connection[Any], name: str, day: date = DAY) -> CheckResult:
    return run_check(conn, _check(name), day)


# --- shipped config ---------------------------------------------------------


def test_load_checks_reads_the_six_shipped_checks() -> None:
    checks = load_checks()
    assert [c.name for c in checks] == list(EXPECTED)
    for check in checks:
        severity, params = EXPECTED[check.name]
        assert check.severity == severity
        assert dict(check.params) == params
        assert check.description
        assert check.sql.strip()


# --- malformed config -------------------------------------------------------


def _setup(
    tmp_path: Path, toml: str, sqls: dict[str, str] | None = None
) -> tuple[Path, Path]:
    sql_dir = tmp_path / "sql"
    sql_dir.mkdir()
    for name, text in (sqls if sqls is not None else {"one": "SELECT 1"}).items():
        (sql_dir / f"{name}.sql").write_text(text)
    path = tmp_path / "checks.toml"
    path.write_text(toml)
    return path, sql_dir


GOOD = '[checks.one]\nseverity = "advisory"\ndescription = "d"\n'


def test_load_checks_accepts_a_minimal_config(tmp_path: Path) -> None:
    path, sql_dir = _setup(tmp_path, GOOD)
    (check,) = load_checks(path, sql_dir)
    assert check.name == "one"
    assert check.sql == "SELECT 1"
    assert dict(check.params) == {}


@pytest.mark.parametrize(
    ("toml", "sqls", "message"),
    [
        ("", None, "checks"),
        ("checks = 3\n", None, "checks"),
        ("[checks]\n", None, "checks"),
        ('[checks.one]\nseverity = "advisory"\n', None, "one"),
        (GOOD + "extra = 1\n", None, "one"),
        ('[checks.one]\nseverity = "fatal"\ndescription = "d"\n', None, "one"),
        ('[checks.one]\nseverity = "advisory"\ndescription = ""\n', None, "one"),
        ('[checks.one]\nseverity = "advisory"\ndescription = 4\n', None, "one"),
        (GOOD + "[checks.one.params]\nx = true\n", None, "one"),
        (GOOD + '[checks.one.params]\nx = "a"\n', None, "one"),
        (GOOD + "params = 3\n", None, "one"),
        (GOOD, {}, "one"),
        (GOOD, {"one": "SELECT 1", "two": "SELECT 2"}, "two"),
        (GOOD, {"one": "SELECT %(nope)s"}, "nope"),
        (GOOD, {"one": "SELECT 'a%'"}, "one"),
        (GOOD, {"one": "SELECT 1 -- 5 % 2"}, "one"),
    ],
    ids=[
        "no-checks-key",
        "checks-not-table",
        "empty-checks",
        "missing-description",
        "unknown-key",
        "bad-severity",
        "empty-description",
        "description-not-str",
        "bool-param",
        "str-param",
        "params-not-table",
        "missing-sql",
        "orphan-sql",
        "undeclared-placeholder",
        "stray-percent",
        "percent-in-comment",
    ],
)
def test_load_checks_rejects_a_malformed_config(
    tmp_path: Path, toml: str, sqls: dict[str, str] | None, message: str
) -> None:
    path, sql_dir = _setup(tmp_path, toml, sqls)
    with pytest.raises(ChecksConfigError, match=message):
        load_checks(path, sql_dir)


def test_load_checks_allows_declared_params_and_utc_date(tmp_path: Path) -> None:
    toml = GOOD + "[checks.one.params]\nx = 2\ny = 0.5\n"
    sqls = {"one": "SELECT %(utc_date)s::date, %(x)s, %(y)s"}
    path, sql_dir = _setup(tmp_path, toml, sqls)
    (check,) = load_checks(path, sql_dir)
    assert dict(check.params) == {"x": 2, "y": 0.5}


def test_run_check_rejects_a_datetime() -> None:
    with pytest.raises(TypeError, match="date"):
        run_check(cast(Any, None), _check("srid_not_9473"), datetime(2026, 1, 15))


# --- exit codes -------------------------------------------------------------


def _result(severity: str, *, failed: bool) -> CheckResult:
    check = Check(name="c", severity=severity, description="d", params={}, sql="")
    rows: tuple[tuple[Any, ...], ...] = ((1,),) if failed else ()
    return CheckResult(check=check, columns=("a",), rows=rows)


def test_check_result_failed_follows_its_rows() -> None:
    assert _result(BLOCKING, failed=True).failed
    assert not _result(BLOCKING, failed=False).failed


def test_exit_code_is_zero_when_nothing_failed() -> None:
    results = [_result(BLOCKING, failed=False), _result(ADVISORY, failed=False)]
    assert exit_code([]) == EXIT_OK == 0
    assert exit_code(results) == 0


def test_exit_code_is_four_when_only_advisory_checks_failed() -> None:
    results = [_result(BLOCKING, failed=False), _result(ADVISORY, failed=True)]
    assert exit_code(results) == EXIT_ADVISORY == 4


def test_exit_code_is_three_when_a_blocking_check_failed() -> None:
    results = [_result(BLOCKING, failed=True), _result(ADVISORY, failed=False)]
    assert exit_code(results) == EXIT_BLOCKING == 3


def test_exit_code_prefers_blocking_over_advisory() -> None:
    results = [_result(BLOCKING, failed=True), _result(ADVISORY, failed=True)]
    assert exit_code(results) == EXIT_BLOCKING


# --- mart helpers -----------------------------------------------------------


def _insert_daily(
    conn: psycopg.Connection[Any],
    day: date,
    version_id: int,
    poa: str,
    radius: int,
    buildings: int,
    *,
    hotspots: int = 1,
    ratio: float | None = None,
    dwellings: float | None = None,
) -> None:
    conn.execute(
        "INSERT INTO mart.exposure_daily (utc_date, poa_code_2021, radius_m, "
        "building_version_id, filter_profile, buildings_exposed, hotspots, "
        "abs_dwellings_exposed, osm_buildings_per_dwelling) "
        "VALUES (%s, %s, %s, %s, 'default', %s, %s, %s, %s)",
        (
            day,
            poa,
            radius,
            version_id,
            buildings,
            hotspots,
            float(buildings) if dwellings is None else dwellings,
            ratio,
        ),
    )


def _mark_computed(conn: psycopg.Connection[Any], day: date, version_id: int) -> None:
    conn.execute(
        "INSERT INTO mart.exposure_computed (utc_date, filter_profile, "
        "building_version_id) VALUES (%s, 'default', %s) ON CONFLICT DO NOTHING",
        (day, version_id),
    )


def _seed_mart(
    conn: psycopg.Connection[Any],
    version_id: int,
    day: date,
    rows: dict[tuple[str, int], int],
) -> None:
    """Mark `day` computed and insert (poa, radius) -> buildings rows."""
    _mark_computed(conn, day, version_id)
    for (poa, radius), buildings in rows.items():
        _insert_daily(conn, day, version_id, poa, radius, buildings)


# --- mart schema ------------------------------------------------------------


def test_exposure_daily_primary_key_columns(conn: psycopg.Connection[Any]) -> None:
    rows = conn.execute(
        "SELECT a.attname FROM pg_index i "
        "JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = ANY(i.indkey) "
        "WHERE i.indrelid = 'mart.exposure_daily'::regclass AND i.indisprimary"
    ).fetchall()
    assert {row[0] for row in rows} == {
        "utc_date",
        "filter_profile",
        "building_version_id",
        "poa_code_2021",
        "radius_m",
    }


def test_exposure_daily_counts_have_check_constraints(
    conn: psycopg.Connection[Any],
) -> None:
    rows = conn.execute(
        "SELECT DISTINCT a.attname FROM pg_constraint c "
        "JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey) "
        "WHERE c.conrelid = 'mart.exposure_daily'::regclass AND c.contype = 'c'"
    ).fetchall()
    assert {"buildings_exposed", "hotspots"} <= {row[0] for row in rows}


def test_exposure_daily_rejects_duplicates_and_negative_counts(
    conn: psycopg.Connection[Any],
) -> None:
    version = eh.add_building_version(conn, date(2026, 11, 1))
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6001", 1000, 5)
    with pytest.raises(psycopg.errors.UniqueViolation):
        _insert_daily(conn, DAY, version, "6001", 1000, 6)
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_daily(conn, DAY, version, "6001", 5000, -1)
    with pytest.raises(psycopg.errors.CheckViolation):
        _insert_daily(conn, DAY, version, "6001", 5000, 1, hotspots=-1)


# --- 1. srid_not_9473 -------------------------------------------------------


def test_srid_check_flags_a_table_in_another_srid(
    conn: psycopg.Connection[Any],
) -> None:
    conn.execute("CREATE TABLE ref.bad_srid (id int, geom geometry(Point, 4326))")
    result = _run(conn, "srid_not_9473")
    assert result.columns == ("table_schema", "table_name", "column_name", "srid")
    assert result.rows == (("ref", "bad_srid", "geom", 4326),)
    assert result.failed


def test_srid_check_passes_on_a_migrated_database(
    conn: psycopg.Connection[Any],
) -> None:
    result = _run(conn, "srid_not_9473")
    assert result.rows == ()
    assert not result.failed


# --- 2. buildings_exposed_above_poa_buildings -------------------------------


def test_poa_buildings_check_flags_an_impossible_count(
    conn: psycopg.Connection[Any],
) -> None:
    fixture = eh.seed_hand_fixture(conn)
    compute_exposure(conn, eh.start_run(conn), DAY)
    conn.execute(
        "UPDATE mart.exposure_daily SET buildings_exposed = 1000 "
        "WHERE poa_code_2021 = '6001' AND radius_m = 1000"
    )
    result = _run(conn, "buildings_exposed_above_poa_buildings")
    assert result.columns == (
        "utc_date",
        "filter_profile",
        "building_version_id",
        "poa_code_2021",
        "radius_m",
        "buildings_exposed",
        "poa_buildings",
    )
    assert result.rows == ((DAY, "default", fixture.version_id, "6001", 1000, 1000, 3),)


def test_poa_buildings_check_passes_on_computed_data(
    conn: psycopg.Connection[Any],
) -> None:
    eh.seed_hand_fixture(conn)
    compute_exposure(conn, eh.start_run(conn), DAY)
    assert eh.mart_rows(conn)
    assert _run(conn, "buildings_exposed_above_poa_buildings").rows == ()


# --- 3. nrt_slice_after_sp_fetch --------------------------------------------

SP_PATH = "raw/firms_viirs_noaa20_sp/20260116T020000Z/VIIRS_NOAA20_SP_2026-01-15.csv"


def _fetch_log(
    conn: psycopg.Connection[Any], dataset: str, path: str, as_of: str
) -> None:
    conn.execute(
        "INSERT INTO meta.fetch_log (dataset, as_of, url_redacted, path, sha256, "
        "bytes) VALUES (%s, %s, 'u', %s, %s, 1)",
        (dataset, as_of, path, "0" * 64),
    )


def test_nrt_slice_check_flags_a_slice_still_nrt_after_the_sp_fetch(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_hotspot(conn, "a", eh.X0, eh.Y0, product="NRT")
    _fetch_log(conn, "firms_viirs_noaa20_sp", SP_PATH, "20260116T020000Z")
    result = _run(conn, "nrt_slice_after_sp_fetch")
    assert result.columns == ("sensor", "utc_date", "slice_sha256", "sp_as_of")
    assert result.rows == (("VIIRS_NOAA20", DAY, "0" * 64, "20260116T020000Z"),)


def test_nrt_slice_check_gives_one_row_for_repeated_sp_fetches(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_hotspot(conn, "a", eh.X0, eh.Y0, product="NRT")
    _fetch_log(conn, "firms_viirs_noaa20_sp", SP_PATH, "20260116T020000Z")
    _fetch_log(
        conn,
        "firms_viirs_noaa20_sp",
        SP_PATH.replace("20260116T020000Z", "20260117T020000Z"),
        "20260117T020000Z",
    )
    assert len(_run(conn, "nrt_slice_after_sp_fetch").rows) == 1


def test_nrt_slice_check_passes_with_only_an_nrt_fetch(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_hotspot(conn, "a", eh.X0, eh.Y0, product="NRT")
    _fetch_log(
        conn,
        "firms_viirs_noaa20_nrt",
        "raw/firms_viirs_noaa20_nrt/20260115T120000Z/VIIRS_NOAA20_NRT_2026-01-15.csv",
        "20260115T120000Z",
    )
    assert _run(conn, "nrt_slice_after_sp_fetch").rows == ()


def test_nrt_slice_check_passes_when_the_sp_fetch_is_another_date(
    conn: psycopg.Connection[Any],
) -> None:
    eh.add_hotspot(conn, "a", eh.X0, eh.Y0, product="NRT")
    _fetch_log(
        conn,
        "firms_viirs_noaa20_sp",
        SP_PATH.replace("2026-01-15", "2026-01-14"),
        "20260116T020000Z",
    )
    assert _run(conn, "nrt_slice_after_sp_fetch").rows == ()


# --- 4. hotspot_count_above_p99 ---------------------------------------------


def _seed_history(conn: psycopg.Connection[Any], days: int) -> None:
    """One hotspot per day on the `days` days before DAY."""
    for offset in range(1, days + 1):
        day = DAY - timedelta(days=offset)
        eh.add_hotspot(conn, f"history-{offset}", eh.X0, eh.Y0, day=day)


def _seed_day(conn: psycopg.Connection[Any], count: int) -> None:
    for index in range(count):
        eh.add_hotspot(conn, f"today-{index}", eh.X0 + index * 100, eh.Y0)


def test_p99_check_flags_a_spike_after_enough_history(
    conn: psycopg.Connection[Any],
) -> None:
    _seed_history(conn, 30)
    _seed_day(conn, 3)
    result = _run(conn, "hotspot_count_above_p99")
    assert result.columns == (
        "sensor",
        "utc_date",
        "hotspots",
        "history_percentile",
        "history_days",
    )
    assert result.rows == (("VIIRS_NOAA20", DAY, 3, 1.0, 30),)


def test_p99_check_passes_when_the_day_is_within_history(
    conn: psycopg.Connection[Any],
) -> None:
    _seed_history(conn, 30)
    _seed_day(conn, 1)
    assert _run(conn, "hotspot_count_above_p99").rows == ()


def test_p99_check_skips_a_sensor_with_short_history(
    conn: psycopg.Connection[Any],
) -> None:
    _seed_history(conn, 5)
    _seed_day(conn, 3)
    assert _run(conn, "hotspot_count_above_p99").rows == ()


def test_p99_check_counts_zero_detection_days_in_the_history(
    conn: psycopg.Connection[Any],
) -> None:
    _seed_history(conn, 29)
    conn.execute(
        "INSERT INTO core.hotspot_slice (sensor, utc_date, product, source, "
        "version, sha256, row_count) VALUES ('VIIRS_NOAA20', %s, 'NRT', "
        "'VIIRS_NOAA20_NRT', '2', %s, 0)",
        (DAY - timedelta(days=30), "0" * 64),
    )
    _seed_day(conn, 3)
    result = _run(conn, "hotspot_count_above_p99")
    assert [row[4] for row in result.rows] == [30]


# --- 5. exposure_change_vs_previous_date ------------------------------------


@pytest.fixture
def version(conn: psycopg.Connection[Any]) -> int:
    return eh.add_building_version(conn, date(2026, 11, 1))


def _change_rows(conn: psycopg.Connection[Any]) -> tuple[tuple[Any, ...], ...]:
    return _run(conn, "exposure_change_vs_previous_date").rows


def test_change_check_flags_a_large_rise(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 100})
    _seed_mart(conn, version, DAY, {("6001", 1000): 2000})
    result = _run(conn, "exposure_change_vs_previous_date")
    assert result.columns == (
        "poa_code_2021",
        "radius_m",
        "previous_buildings_exposed",
        "buildings_exposed",
    )
    assert result.rows == (("6001", 1000, 100, 2000),)


def test_change_check_flags_a_large_drop(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 2000})
    _seed_mart(conn, version, DAY, {("6001", 1000): 100})
    assert _change_rows(conn) == (("6001", 1000, 2000, 100),)


def test_change_check_ignores_a_ratio_under_the_threshold(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 100})
    _seed_mart(conn, version, DAY, {("6001", 1000): 700})
    assert _change_rows(conn) == ()


def test_change_check_ignores_a_small_absolute_change(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 10})
    _seed_mart(conn, version, DAY, {("6001", 1000): 400})
    assert _change_rows(conn) == ()


def test_change_check_ignores_a_key_present_on_one_date_only(
    conn: psycopg.Connection[Any], version: int
) -> None:
    # A fire starting or ending is not a data fault.
    _seed_mart(conn, version, PREV, {("6001", 1000): 2000})
    _seed_mart(conn, version, DAY, {("6002", 1000): 2000})
    assert _change_rows(conn) == ()


def test_change_check_ignores_a_computed_empty_previous_date(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {})
    _seed_mart(conn, version, DAY, {("6001", 1000): 2000})
    assert _change_rows(conn) == ()


def test_change_check_ignores_a_rise_from_under_the_minimum_base(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 49})
    _seed_mart(conn, version, DAY, {("6001", 1000): 2000})
    assert _change_rows(conn) == ()


def test_change_check_flags_a_rise_from_exactly_the_minimum_base(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 50})
    _seed_mart(conn, version, DAY, {("6001", 1000): 2000})
    assert _change_rows(conn) == (("6001", 1000, 50, 2000),)


def test_change_check_applies_the_minimum_base_to_the_smaller_side_of_a_drop(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 2000, ("6002", 1000): 2000})
    _seed_mart(conn, version, DAY, {("6001", 1000): 49, ("6002", 1000): 50})
    assert _change_rows(conn) == (("6002", 1000, 2000, 50),)


def test_change_check_returns_nothing_when_the_previous_date_is_not_computed(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, DAY, {("6001", 1000): 2000})
    assert _change_rows(conn) == ()


def test_change_check_returns_nothing_when_the_current_date_is_not_computed(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _seed_mart(conn, version, PREV, {("6001", 1000): 2000})
    assert _change_rows(conn) == ()


# --- 6. low_buildings_per_dwelling ------------------------------------------


LOW = "low_buildings_per_dwelling"
LOW_COLUMNS = (
    "poa_code_2021",
    "radius_m",
    "buildings_exposed",
    "abs_dwellings_exposed",
    "osm_buildings_per_dwelling",
)


def test_low_ratio_check_flags_only_low_ratios_with_enough_dwellings(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    _insert_daily(conn, DAY, version, "6002", 1000, 150, dwellings=300.0, ratio=0.5)
    _insert_daily(conn, DAY, version, "6003", 1000, 0, dwellings=0.0, ratio=None)
    _insert_daily(conn, DAY, version, "6004", 1000, 30, dwellings=300.0, ratio=0.1)
    result = _run(conn, LOW)
    assert result.columns == LOW_COLUMNS
    assert result.rows == (("6001", 1000, 15, 300.0, 0.05),)


def test_low_ratio_check_passes_on_healthy_ratios(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6002", 1000, 150, dwellings=300.0, ratio=0.5)
    _insert_daily(conn, DAY, version, "6003", 1000, 0, dwellings=0.0, ratio=None)
    assert _run(conn, LOW).rows == ()


def test_low_ratio_check_ignores_a_ratio_with_too_few_dwellings(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6001", 1000, 12, dwellings=249.0, ratio=0.05)
    assert _run(conn, LOW).rows == ()


def test_low_ratio_check_flags_a_ratio_with_exactly_the_minimum_dwellings(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6001", 1000, 12, dwellings=250.0, ratio=0.05)
    assert _run(conn, LOW).rows == (("6001", 1000, 12, 250.0, 0.05),)


def test_low_ratio_check_reports_a_gap_once_per_building_version(
    conn: psycopg.Connection[Any], version: int
) -> None:
    for day in (PREV, DAY):
        _mark_computed(conn, day, version)
        _insert_daily(conn, day, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    assert _run(conn, LOW).rows == ()
    assert _run(conn, LOW, PREV).rows == (("6001", 1000, 15, 300.0, 0.05),)


def test_low_ratio_check_reports_the_gap_again_under_a_newer_building_version(
    conn: psycopg.Connection[Any], version: int
) -> None:
    newer = eh.add_building_version(conn, date(2026, 11, 2))
    _mark_computed(conn, PREV, version)
    _insert_daily(conn, PREV, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    _mark_computed(conn, DAY, newer)
    _insert_daily(conn, DAY, newer, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    assert _run(conn, LOW).rows == (("6001", 1000, 15, 300.0, 0.05),)


def test_low_ratio_check_treats_each_radius_separately(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _mark_computed(conn, PREV, version)
    _insert_daily(conn, PREV, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    _insert_daily(conn, DAY, version, "6001", 5000, 15, dwellings=300.0, ratio=0.05)
    assert _run(conn, LOW).rows == (("6001", 5000, 15, 300.0, 0.05),)


def test_low_ratio_check_ignores_later_dates(
    conn: psycopg.Connection[Any], version: int
) -> None:
    later = DAY + timedelta(days=1)
    for day in (DAY, later):
        _mark_computed(conn, day, version)
        _insert_daily(conn, day, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    assert _run(conn, LOW).rows == (("6001", 1000, 15, 300.0, 0.05),)


def test_low_ratio_check_flags_a_row_that_was_healthy_the_day_before(
    conn: psycopg.Connection[Any], version: int
) -> None:
    _mark_computed(conn, PREV, version)
    _insert_daily(conn, PREV, version, "6001", 1000, 150, dwellings=300.0, ratio=0.5)
    _mark_computed(conn, DAY, version)
    _insert_daily(conn, DAY, version, "6001", 1000, 15, dwellings=300.0, ratio=0.05)
    assert _run(conn, LOW).rows == (("6001", 1000, 15, 300.0, 0.05),)


# --- run_checks -------------------------------------------------------------


def test_run_checks_runs_every_check_and_leaves_the_data_alone(
    conn: psycopg.Connection[Any],
) -> None:
    eh.seed_hand_fixture(conn)
    compute_exposure(conn, eh.start_run(conn), DAY)
    before = eh.mart_checksum(conn)
    results = run_checks(conn, DAY)
    assert [r.check.name for r in results] == list(EXPECTED)
    assert eh.mart_checksum(conn) == before
    assert exit_code(results) in {EXIT_OK, EXIT_ADVISORY}


# --- the check command ------------------------------------------------------

CHECK_DATE = "2026-01-15"
BREAK_MART = (
    "UPDATE mart.exposure_daily SET buildings_exposed = 1000 "
    "WHERE poa_code_2021 = '6001' AND radius_m = 1000"
)


def _invoke(*args: str, env: dict[str, str] | None = None) -> Any:
    return CliRunner().invoke(build_app(), ["check", *args], env=env)


def _computed(conn: psycopg.Connection[Any]) -> None:
    eh.seed_hand_fixture(conn)
    compute_exposure(conn, eh.start_run(conn), DAY)


def _sp_fetch(conn: psycopg.Connection[Any]) -> None:
    _fetch_log(conn, "firms_viirs_noaa20_sp", SP_PATH, "20260116T020000Z")


def _status(output: str, name: str) -> str:
    line = next(ln for ln in output.splitlines() if ln.startswith(name))
    return line.split()[2]


def test_help_lists_check() -> None:
    result = CliRunner().invoke(build_app(), ["--help"])
    assert result.exit_code == 0
    assert "check" in result.output


def test_check_missing_dsn_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = _invoke("--date", CHECK_DATE)
    assert result.exit_code == 2
    assert "a database DSN is required" in result.output


def test_check_bad_date_exits_2() -> None:
    result = _invoke("--date", "2026-13-01", "--dsn", "postgresql://unused")
    assert result.exit_code == 2
    assert "invalid --date '2026-13-01'; use YYYY-MM-DD" in result.output


@pytest.mark.db
def test_check_clean_data_exits_0(db_dsn: str, conn: psycopg.Connection[Any]) -> None:
    _computed(conn)
    result = _invoke("--date", CHECK_DATE, "--dsn", db_dsn)
    assert result.exit_code == 0, result.output
    for name in EXPECTED:
        assert _status(result.output, name) == "pass"
    assert result.output.splitlines()[0].split() == [
        "check",
        "severity",
        "status",
        "violations",
    ]
    assert f"check {CHECK_DATE}: 0 blocking and 0 advisory failed" in result.output


@pytest.mark.db
def test_check_blocking_violation_exits_3(
    db_dsn: str, conn: psycopg.Connection[Any]
) -> None:
    _computed(conn)
    conn.execute(BREAK_MART)
    result = _invoke("--date", CHECK_DATE, "--dsn", db_dsn)
    assert result.exit_code == 3, result.output
    assert _status(result.output, "buildings_exposed_above_poa_buildings") == "FAIL"
    assert "buildings_exposed_above_poa_buildings violations:" in result.output
    assert f"check {CHECK_DATE}: 1 blocking and 0 advisory failed" in result.output


@pytest.mark.db
def test_check_blocking_wins_over_advisory(
    db_dsn: str, conn: psycopg.Connection[Any]
) -> None:
    _computed(conn)
    conn.execute(BREAK_MART)
    _sp_fetch(conn)
    result = _invoke("--date", CHECK_DATE, "--dsn", db_dsn)
    assert result.exit_code == 3, result.output
    assert _status(result.output, "nrt_slice_after_sp_fetch") == "FAIL"
    assert f"check {CHECK_DATE}: 1 blocking and 1 advisory failed" in result.output


@pytest.mark.db
def test_check_advisory_only_exits_4(
    db_dsn: str, conn: psycopg.Connection[Any]
) -> None:
    _computed(conn)
    _sp_fetch(conn)
    result = _invoke("--date", CHECK_DATE, "--dsn", db_dsn)
    assert result.exit_code == 4, result.output
    assert _status(result.output, "nrt_slice_after_sp_fetch") == "FAIL"
    assert f"check {CHECK_DATE}: 0 blocking and 1 advisory failed" in result.output


@pytest.mark.db
def test_check_reads_dsn_from_env(db_dsn: str, conn: psycopg.Connection[Any]) -> None:
    _computed(conn)
    result = _invoke("--date", CHECK_DATE, env={"FIRE_EXPOSURE_DSN": db_dsn})
    assert result.exit_code == 0, result.output


@pytest.mark.db
def test_check_prints_no_dsn(db_dsn: str, conn: psycopg.Connection[Any]) -> None:
    _computed(conn)
    result = _invoke("--date", CHECK_DATE, "--dsn", db_dsn)
    assert db_dsn not in result.output
    bad = _invoke("--date", CHECK_DATE, "--dsn", db_dsn.replace("55432", "1"))
    assert bad.exit_code == 1
    assert db_dsn not in bad.output


# --- walkthrough ------------------------------------------------------------


def _assert_walkthrough_headings(name: str) -> None:
    path = Path(__file__).resolve().parents[1] / "docs" / "walkthroughs" / name
    text = path.read_text(encoding="utf-8")
    assert "—" not in text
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


def test_walkthrough_has_required_headings_in_order() -> None:
    _assert_walkthrough_headings("19-checks.md")


def test_advisory_threshold_walkthrough_has_required_headings_in_order() -> None:
    _assert_walkthrough_headings("47-advisory-check-thresholds.md")
