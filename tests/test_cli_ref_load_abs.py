"""Tests for the `ref load-abs` command, run against the synthetic fixtures."""

import shutil
import zipfile
from pathlib import Path

import psycopg
import pytest
from typer.testing import CliRunner

from fire_exposure.cli import build_app
from fire_exposure.config import DATA_ROOT_ENV
from fire_exposure.db import connect, migrate
from fire_exposure.sources.abs import DATASETS

FIXTURES = Path(__file__).parent / "fixtures" / "abs"
SHP_DIR = FIXTURES / "shp"
MB_NAME = "MB_2021_AUST_GDA2020"
POA_NAME = "POA_2021_AUST_GDA2020"
WGS84_PRJ = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137,'
    '298.257223563]],PRIMEM["Greenwich",0],UNIT["Degree",0.0174532925199433],'
    'AUTHORITY["EPSG","4326"]]'
)
AS_OF = "20261120T000000Z"
LOADED_LINES = [
    "loaded edition ASGS Edition 3 state 5",
    "mesh blocks: 4 (1 without geometry)",
    "postal areas: loaded 2 of 3 selected; skipped: 9797",
    "geometry repairs: 1",
]


def fixture_options() -> list[str]:
    return [
        "--mb",
        str(SHP_DIR / "mb" / f"{MB_NAME}.shp"),
        "--poa",
        str(SHP_DIR / "poa" / f"{POA_NAME}.shp"),
        "--counts",
        str(FIXTURES / "abs_mb_counts_2021.xlsx"),
        "--allocation",
        str(FIXTURES / "abs_mb_poa_2021.xlsx"),
    ]


def prepared(db_dsn: str) -> psycopg.Connection[tuple[object, ...]]:
    conn = connect(db_dsn)
    migrate(conn)
    return conn


def zip_components(source: Path, stem: str, destination: Path) -> None:
    with zipfile.ZipFile(destination, "w") as archive:
        for path in sorted(source.glob(f"{stem}.*")):
            archive.write(path, path.name)


def lay_out_raw(data_root: Path, *, skip: str | None = None) -> None:
    """Place the fixture files where `ref fetch-abs` would have landed them."""
    sources = {
        "abs_mb_counts_2021": FIXTURES / "abs_mb_counts_2021.xlsx",
        "abs_mb_poa_2021": FIXTURES / "abs_mb_poa_2021.xlsx",
    }
    for dataset in DATASETS:
        if dataset.dataset == skip:
            continue
        target = data_root / "raw" / dataset.dataset / AS_OF / dataset.filename
        target.parent.mkdir(parents=True)
        if dataset.dataset == "abs_mb_2021":
            zip_components(SHP_DIR / "mb", MB_NAME, target)
        elif dataset.dataset == "abs_poa_2021":
            zip_components(SHP_DIR / "poa", POA_NAME, target)
        else:
            shutil.copyfile(sources[dataset.dataset], target)


def test_ref_help_lists_load_abs() -> None:
    result = CliRunner().invoke(build_app(), ["ref", "--help"])
    assert result.exit_code == 0
    assert "load-abs" in result.output


def test_missing_dsn_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRE_EXPOSURE_DSN", raising=False)
    result = CliRunner().invoke(build_app(), ["ref", "load-abs", *fixture_options()])
    assert result.exit_code == 2
    assert "FIRE_EXPOSURE_DSN" in result.output


def test_unknown_area_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", "postgresql://u@127.0.0.1:1/none")
    result = CliRunner().invoke(
        build_app(), ["ref", "load-abs", "--area", "nowhere", *fixture_options()]
    )
    assert result.exit_code == 2
    assert "unknown area 'nowhere'" in result.output


@pytest.mark.parametrize("missing", [d.dataset for d in DATASETS])
def test_missing_default_file_exits_1_naming_it(
    missing: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lay_out_raw(tmp_path, skip=missing)
    monkeypatch.setenv(DATA_ROOT_ENV, str(tmp_path))
    result = CliRunner().invoke(
        build_app(), ["ref", "load-abs", "--dsn", "postgresql://u@127.0.0.1:1/none"]
    )
    assert result.exit_code == 1
    assert missing in result.output
    assert "ref fetch-abs" in result.output


@pytest.mark.db
def test_load_abs_reports_counts_and_writes_rows(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    result = CliRunner().invoke(
        build_app(), ["ref", "load-abs", "--dsn", db_dsn, *fixture_options()]
    )
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == LOADED_LINES
    mesh_blocks = conn.execute("SELECT count(*) FROM ref.mesh_block").fetchone()
    postal_areas = conn.execute("SELECT count(*) FROM ref.postal_area").fetchone()
    no_geom = conn.execute(
        "SELECT count(*) FROM ref.mesh_block WHERE geom IS NULL"
    ).fetchone()
    assert mesh_blocks == (4,)
    assert postal_areas == (2,)
    assert no_geom == (1,)


@pytest.mark.db
def test_second_run_prints_unchanged(db_dsn: str) -> None:
    prepared(db_dsn)
    runner = CliRunner()
    args = ["ref", "load-abs", "--dsn", db_dsn, *fixture_options()]
    assert runner.invoke(build_app(), args).exit_code == 0
    again = runner.invoke(build_app(), args)
    assert again.exit_code == 0, again.output
    assert again.output.splitlines() == [
        "unchanged edition ASGS Edition 3 state 5",
        *LOADED_LINES[1:],
    ]


@pytest.mark.db
def test_dsn_comes_from_the_environment(
    db_dsn: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared(db_dsn)
    monkeypatch.setenv("FIRE_EXPOSURE_DSN", db_dsn)
    result = CliRunner().invoke(build_app(), ["ref", "load-abs", *fixture_options()])
    assert result.exit_code == 0, result.output


@pytest.mark.db
def test_crs_mismatch_exits_1_with_the_error_text(db_dsn: str, tmp_path: Path) -> None:
    conn = prepared(db_dsn)
    root = tmp_path / "shp"
    shutil.copytree(SHP_DIR, root)
    (root / "mb" / f"{MB_NAME}.prj").write_text(WGS84_PRJ)
    options = fixture_options()
    options[1] = str(root / "mb" / f"{MB_NAME}.shp")
    result = CliRunner().invoke(
        build_app(), ["ref", "load-abs", "--dsn", db_dsn, *options]
    )
    assert result.exit_code == 1
    assert "EPSG:4326" in result.output
    assert db_dsn not in result.output
    assert conn.execute("SELECT count(*) FROM ref.mesh_block").fetchone() == (0,)


@pytest.mark.db
def test_defaults_come_from_the_newest_raw_files(
    db_dsn: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prepared(db_dsn)
    data_root = tmp_path / "data"
    lay_out_raw(data_root)
    # An older fetch with unusable content must be ignored.
    for dataset in DATASETS:
        older = data_root / "raw" / dataset.dataset / "20250101T000000Z"
        older.mkdir()
        (older / dataset.filename).write_bytes(b"not a real file")
    monkeypatch.setenv(DATA_ROOT_ENV, str(data_root))
    result = CliRunner().invoke(build_app(), ["ref", "load-abs", "--dsn", db_dsn])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == LOADED_LINES
    assert (data_root / "interim" / "abs").is_dir()
