"""Golden run: the committed Wooroloo fixture through the whole pipeline, no network.

Covers the demo loader, a stored-output regression of the mart, byte-identical
reruns, a mutated hotspot that must break the regression, the 6558 figure and
the `demo` command.
"""

import csv
import json
import shutil
import socket
import urllib.request
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Any

import psycopg
import pytest
from psycopg import sql
from pytest_regressions.data_regression import DataRegressionFixture
from typer.testing import CliRunner

from conftest import admin_dsn
from fire_exposure import demo
from fire_exposure.cli import build_app, hotspots

POA = "6558"
DAY = date(2021, 2, 1)
# (longitude, latitude) near the Wooroloo buildings. The townsite itself
# (116.31, -31.80) has no counted hotspot within 1 km of a 6558 building: its
# nearest SNPP detections are 1.3 km or more away, so moving one changes nothing.
TOWNSITE = (116.328, -31.783)


def unique_name() -> str:
    return f"golden_{uuid.uuid4().hex[:12]}"


def drop_database(name: str) -> None:
    with psycopg.connect(admin_dsn(), autocommit=True) as conn:
        conn.execute(
            sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                sql.Identifier(name)
            )
        )


@contextmanager
def pipeline_database(fixture_dir: Path = demo.FIXTURE_DIR) -> Iterator[str]:
    """Build a database, run the pipeline into it, yield its DSN, always drop it."""
    name = unique_name()
    try:
        dsn = demo.build_database(admin_dsn(), name, fixture_dir)
        demo.run_pipeline(dsn, fixture_dir)
        yield dsn
    finally:
        drop_database(name)


def figure(dsn: str, radius: int) -> tuple[int, int]:
    rows = [
        r
        for r in demo.exposed_rows(dsn)
        if r[0] == DAY and r[1] == POA and r[2] == radius
    ]
    assert len(rows) == 1
    return rows[0][3], rows[0][4]


@pytest.mark.db
def test_golden_mart_matches_stored_output(
    data_regression: DataRegressionFixture,
) -> None:
    # Adapted from swan-wetland-change/tests/test_golden_run.py at 0e22845
    with pipeline_database() as dsn:
        data_regression.check(demo.snapshot(dsn))


@pytest.mark.db
def test_two_runs_are_byte_identical() -> None:
    with pipeline_database() as first, pipeline_database() as second:
        a = json.dumps(demo.snapshot(first), sort_keys=True).encode()
        b = json.dumps(demo.snapshot(second), sort_keys=True).encode()
        assert a == b
        query = (
            "SELECT content_sha256 FROM mart.exposure_history_version "
            "ORDER BY utc_date, version_no"
        )
        with psycopg.connect(first) as c1, psycopg.connect(second) as c2:
            hashes_a = c1.execute(query).fetchall()
            hashes_b = c2.execute(query).fetchall()
        assert hashes_a
        assert hashes_a == hashes_b


def mutate_nearest_snpp_hotspot(fixture_copy: Path) -> None:
    """Move the SNPP hotspot nearest the townsite 0.5 degrees east."""
    path = fixture_copy / "firms" / "VIIRS_SNPP_SP_2021-02-01.csv"
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = next(reader)
        rows = list(reader)
    lat_i, lon_i = header.index("latitude"), header.index("longitude")

    def distance(row: list[str]) -> float:
        return (float(row[lon_i]) - TOWNSITE[0]) ** 2 + (
            float(row[lat_i]) - TOWNSITE[1]
        ) ** 2

    nearest = min(rows, key=distance)
    nearest[lon_i] = f"{float(nearest[lon_i]) + 0.5:.5f}"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


@pytest.mark.db
def test_changed_hotspot_coordinate_fails_regression(
    tmp_path: Path, data_regression: DataRegressionFixture
) -> None:
    stored = (
        Path(__file__).parent
        / "test_golden_run"
        / "test_golden_mart_matches_stored_output.yml"
    )
    assert stored.is_file(), "stored golden yml is committed with the tests"
    # Check against a scratch copy so `--force-regen` can never overwrite the
    # committed golden file with the mutated snapshot.
    expected = tmp_path / "expected.yml"
    shutil.copyfile(stored, expected)
    copy = tmp_path / "golden_wooroloo"
    shutil.copytree(demo.FIXTURE_DIR, copy)
    mutate_nearest_snpp_hotspot(copy)
    with pipeline_database() as base, pipeline_database(copy) as mutated:
        baseline_hotspots = figure(base, 1000)[1]
        mutated_hotspots = figure(mutated, 1000)[1]
        assert mutated_hotspots < baseline_hotspots
        with pytest.raises((AssertionError, pytest.fail.Exception)):
            data_regression.check(demo.snapshot(mutated), fullpath=expected)


@pytest.mark.db
def test_wooroloo_postal_area_figure() -> None:
    with pipeline_database() as dsn:
        for radius in (1000, 5000, 10000):
            buildings, hotspot_count = figure(dsn, radius)
            print(
                f"POA {POA} {DAY} {radius} m: {buildings} buildings, "
                f"{hotspot_count} hotspots"
            )
            assert buildings > 0
            assert hotspot_count > 0


@pytest.mark.db
def test_demo_makes_no_network_call_and_prints_6558(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def forbidden(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("network access attempted")

    monkeypatch.setattr(hotspots, "OPENER", forbidden)
    monkeypatch.setattr(urllib.request, "urlopen", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.delenv("FIRMS_MAP_KEY", raising=False)
    name = unique_name()
    try:
        result = CliRunner().invoke(
            build_app(), ["demo", "--dsn", admin_dsn(), "--database", name]
        )
    finally:
        drop_database(name)
    assert result.exit_code == 0, result.output
    assert POA in result.output
    lines = [
        line
        for line in result.output.splitlines()
        if line.startswith("2021-02-01") and POA in line and "1000 m" in line
    ]
    assert len(lines) == 1
    assert f"database {name} on " in result.output
    assert "password" not in result.output


def test_invalid_database_name_exits_2() -> None:
    result = CliRunner().invoke(
        build_app(),
        ["demo", "--dsn", "postgresql://nobody@127.0.0.1:1/x", "--database", "Demo;x"],
    )
    assert result.exit_code == 2
    assert "invalid --database" in result.output


def test_missing_fixture_directory_exits_1(tmp_path: Path) -> None:
    result = CliRunner().invoke(
        build_app(), ["demo", "--fixture", str(tmp_path / "absent")]
    )
    assert result.exit_code == 1
    assert "fixture" in result.output


def test_manifest_dates_span_the_fixture() -> None:
    dates = demo.fixture_dates(demo.load_manifest(demo.FIXTURE_DIR))
    assert dates[0] == date(2021, 1, 31)
    assert dates[-1] == date(2021, 2, 6)
    assert len(dates) == 7
