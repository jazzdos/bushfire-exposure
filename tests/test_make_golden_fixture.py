"""Offline tests for scripts/make_golden_fixture.py. No luminosity, no database."""

from __future__ import annotations

import gzip
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from fire_exposure.sources.firms_parse import required_columns

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "make_golden_fixture.py"
SOURCES = ("VIIRS_SNPP_SP", "VIIRS_NOAA20_SP", "MODIS_SP")


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("make_golden_fixture", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_golden_fixture"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script() -> ModuleType:
    return load_script()


def all_selects(script: ModuleType) -> list[str]:
    day = script.DATES[0]
    selects = [script.select_hotspots(source, day, script.BBOX) for source in SOURCES]
    selects += [
        script.select_building(script.BBOX),
        script.select_mesh_block(script.BBOX),
        script.select_postal_area(script.BBOX),
        script.select_static_heat_source(script.BBOX),
    ]
    return selects


def test_every_select_has_an_order_by(script: ModuleType) -> None:
    for select in all_selects(script):
        assert "ORDER BY" in select


def test_selects_are_read_only(script: ModuleType) -> None:
    for select in all_selects(script):
        head = select.lstrip().upper()
        assert head.startswith("SELECT")
        for verb in ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE"):
            assert verb not in head.split()


def test_write_gzip_is_deterministic_with_a_bare_header(
    script: ModuleType, tmp_path: Path
) -> None:
    data = b"a,b\n1,2\n" * 50
    first, second = tmp_path / "one.csv.gz", tmp_path / "two.csv.gz"
    script.write_gzip(first, data)
    script.write_gzip(second, data)
    raw = first.read_bytes()
    assert raw == second.read_bytes()
    assert raw[:2] == b"\x1f\x8b"
    assert raw[3] & 0x08 == 0  # FNAME flag clear
    assert raw[4:8] == b"\x00\x00\x00\x00"  # mtime zero
    assert gzip.decompress(raw) == data


@pytest.mark.parametrize("source", SOURCES)
def test_hotspot_columns_match_the_parser(script: ModuleType, source: str) -> None:
    columns = script.hotspot_columns(source)
    assert len(columns) == len(set(columns))
    assert set(columns) == set(required_columns(source))


def test_hotspot_select_names_each_column(script: ModuleType) -> None:
    select = script.select_hotspots("VIIRS_SNPP_SP", script.DATES[0], script.BBOX)
    for column in script.hotspot_columns("VIIRS_SNPP_SP"):
        assert column in select
    assert "sensor = 'VIIRS_SNPP'" in select


def test_sha256_tree_is_stable_and_sees_changes(
    script: ModuleType, tmp_path: Path
) -> None:
    (tmp_path / "sub").mkdir()
    (tmp_path / "a.txt").write_bytes(b"alpha")
    (tmp_path / "sub" / "b.txt").write_bytes(b"beta")
    first = script.sha256_tree(tmp_path)
    assert first == script.sha256_tree(tmp_path)
    assert sorted(first) == ["a.txt", "sub/b.txt"]
    (tmp_path / "a.txt").write_bytes(b"alphb")
    assert script.sha256_tree(tmp_path) != first


# --- build, install, --check and transport error handling -------------------

HOTSPOT_DAYS = {("VIIRS_SNPP", "2021-02-01"): 2, ("MODIS", "2021-02-03"): 1}


def fake_run_copy(select: str) -> bytes:
    """Canned CSV bytes keyed on the shape of the SELECT, header always first."""
    if select.startswith("SELECT latitude"):
        sensor = select.split("sensor = '")[1].split("'")[0]
        day = select.split("utc_date = DATE '")[1].split("'")[0]
        n = HOTSPOT_DAYS.get((sensor, day), 0)
        return ("latitude,longitude\n" + "-31.8,116.3\n" * n).encode()
    if select.startswith("SELECT extract_date"):
        return b"extract_date,source_sha256,filtered_sha256\n2026-11-21,aa,bb\n"
    if "FROM ref.abs_edition" in select:
        return b"edition,state_code\nASGS Edition 3,5\n"
    return b"id,geom_wkb_hex\n1,00\n2,01\n"


@pytest.fixture
def faked(script: ModuleType, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    monkeypatch.setattr(script, "run_copy", fake_run_copy)
    return script


def test_build_skips_empty_days_and_writes_manifest(
    faked: ModuleType, tmp_path: Path
) -> None:
    faked.build(tmp_path)
    assert sorted(faked.sha256_tree(tmp_path)) == [
        "firms/MODIS_SP_2021-02-03.csv",
        "firms/VIIRS_SNPP_SP_2021-02-01.csv",
        "manifest.json",
        "ref_building.csv.gz",
        "ref_mesh_block.csv.gz",
        "ref_postal_area.csv.gz",
        "ref_static_heat_source.csv.gz",
    ]
    manifest = json.loads((tmp_path / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["row_counts"] == {
        "firms/VIIRS_SNPP_SP_2021-02-01.csv": 2,
        "firms/MODIS_SP_2021-02-03.csv": 1,
        "ref_building.csv.gz": 2,
        "ref_mesh_block.csv.gz": 2,
        "ref_postal_area.csv.gz": 2,
        "ref_static_heat_source.csv.gz": 2,
    }
    assert manifest["abs_edition"] == "ASGS Edition 3"
    assert manifest["state_code"] == "5"
    assert manifest["building_version"]["extract_date"] == "2026-11-21"
    assert manifest["dates"][0] == "2021-01-31"
    assert manifest["dates"][-1] == "2021-02-06"
    assert manifest["firms_sources"] == list(SOURCES)
    assert manifest["bbox"] == {
        "east": 116.45,
        "north": -31.7,
        "south": -31.9,
        "west": 116.2,
    }


def test_build_is_deterministic(faked: ModuleType, tmp_path: Path) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    faked.build(one)
    faked.build(two)
    assert faked.sha256_tree(one) == faked.sha256_tree(two)


def test_install_replaces_stale_files_and_keeps_notice(
    faked: ModuleType, tmp_path: Path
) -> None:
    staged, out = tmp_path / "staged", tmp_path / "out"
    staged.mkdir()
    (out / "firms").mkdir(parents=True)
    faked.build(staged)
    (out / "NOTICE.md").write_text("hand written", encoding="utf-8")
    (out / "manifest.json").write_text("{}", encoding="utf-8")
    (out / "ref_old.csv.gz").write_bytes(b"stale")
    (out / "firms" / "VIIRS_SNPP_SP_2020-01-01.csv").write_bytes(b"stale")
    faked.install(staged, out)
    tree = faked.sha256_tree(out)
    assert (out / "NOTICE.md").read_text(encoding="utf-8") == "hand written"
    assert "ref_old.csv.gz" not in tree
    assert "firms/VIIRS_SNPP_SP_2020-01-01.csv" not in tree
    assert {k: v for k, v in tree.items() if k != "NOTICE.md"} == (
        faked.sha256_tree(staged)
    )


@pytest.mark.parametrize(
    ("rel", "owned"),
    [
        ("manifest.json", True),
        ("ref_building.csv.gz", True),
        ("firms/MODIS_SP_2021-02-03.csv", True),
        ("NOTICE.md", False),
        ("notes.txt", False),
        ("firms/readme.md", False),
        ("other/ref_x.csv.gz", False),
        ("firms/sub/x.csv", False),
    ],
)
def test_is_generated_covers_only_owned_paths(
    script: ModuleType, rel: str, owned: bool
) -> None:
    assert script.is_generated(rel) is owned


def test_install_never_deletes_files_it_does_not_own(
    faked: ModuleType, tmp_path: Path
) -> None:
    staged, out = tmp_path / "staged", tmp_path / "out"
    staged.mkdir()
    out.mkdir()
    faked.build(staged)
    (out / "precious.txt").write_text("keep", encoding="utf-8")
    (out / "sub").mkdir()
    (out / "sub" / "data.csv").write_text("keep", encoding="utf-8")
    faked.install(staged, out)
    assert (out / "precious.txt").read_text(encoding="utf-8") == "keep"
    assert (out / "sub" / "data.csv").read_text(encoding="utf-8") == "keep"


def test_main_refuses_a_non_fixture_out_dir_without_deleting(
    faked: ModuleType, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "wrong"
    out.mkdir()
    (out / "important.csv").write_text("keep", encoding="utf-8")
    assert faked.main(["--out", str(out)]) == 2
    assert "no manifest.json" in capsys.readouterr().err
    assert (out / "important.csv").read_text(encoding="utf-8") == "keep"
    assert not (out / "manifest.json").exists()


def test_main_accepts_a_fresh_out_dir_with_only_a_notice(
    faked: ModuleType, tmp_path: Path
) -> None:
    out = tmp_path / "fresh"
    out.mkdir()
    (out / "NOTICE.md").write_text("n", encoding="utf-8")
    assert faked.main(["--out", str(out)]) == 0
    assert (out / "manifest.json").is_file()
    assert (out / "NOTICE.md").is_file()


def test_main_check_returns_0_1_2(
    faked: ModuleType,
    script: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    out = tmp_path / "out"
    assert faked.main(["--out", str(out)]) == 0
    capsys.readouterr()

    assert faked.main(["--out", str(out), "--check"]) == 0
    assert "matches" in capsys.readouterr().out

    (out / "ref_building.csv.gz").write_bytes(b"changed")
    (out / "firms" / "MODIS_SP_2021-02-03.csv").unlink()
    assert faked.main(["--out", str(out), "--check"]) == 1
    report = capsys.readouterr().out
    assert "ref_building.csv.gz" in report
    assert "firms/MODIS_SP_2021-02-03.csv" in report

    def boom(select: str) -> bytes:
        raise script.ExtractionError("nope")

    monkeypatch.setattr(script, "run_copy", boom)
    assert script.main(["--out", str(out), "--check"]) == 2
    assert "nope" in capsys.readouterr().err


def test_check_ignores_notice_and_does_not_modify_out(
    faked: ModuleType, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    assert faked.main(["--out", str(out)]) == 0
    (out / "NOTICE.md").write_text("hand written", encoding="utf-8")
    before = faked.sha256_tree(out)
    assert faked.main(["--out", str(out), "--check"]) == 0
    assert faked.sha256_tree(out) == before


def test_psql_command_is_interactive_and_read_only(script: ModuleType) -> None:
    command = script.psql_command("SELECT 1")
    assert "-i" in command
    assert "-T" not in command
    assert command[command.index("-e") + 1] == (
        "PGOPTIONS=-cdefault_transaction_read_only=on"
    )
    assert command[:4] == ["docker", "-H", "ssh://luminosity", "exec"]
    assert any(arg.startswith("COPY (SELECT 1) TO STDOUT") for arg in command)


def completed(
    returncode: int, stdout: bytes = b"", stderr: bytes = b""
) -> subprocess.CompletedProcess[bytes]:
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


def test_run_copy_returns_stdout(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, object] = {}

    def fake(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        seen.update(kwargs, cmd=cmd)
        return completed(0, b"a\n1\n")

    monkeypatch.setattr(script.subprocess, "run", fake)
    assert script.run_copy("SELECT 1") == b"a\n1\n"
    assert seen["stdin"] is subprocess.DEVNULL
    assert seen["timeout"] == script.TIMEOUT_SECONDS


def test_run_copy_maps_nonzero_exit(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        script.subprocess,
        "run",
        lambda cmd, **kw: completed(3, stderr=b"permission denied"),
    )
    with pytest.raises(script.ExtractionError, match=r"exit 3.*permission denied"):
        script.run_copy("SELECT 1")


def test_run_copy_maps_timeout(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise subprocess.TimeoutExpired(cmd, 1)

    monkeypatch.setattr(script.subprocess, "run", fake)
    with pytest.raises(script.ExtractionError, match="timed out"):
        script.run_copy("SELECT 1")


def test_run_copy_maps_missing_docker(
    script: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake(cmd: list[str], **kwargs: object) -> subprocess.CompletedProcess[bytes]:
        raise FileNotFoundError("docker")

    monkeypatch.setattr(script.subprocess, "run", fake)
    with pytest.raises(script.ExtractionError, match="docker is not on PATH"):
        script.run_copy("SELECT 1")


def test_single_row_errors(script: ModuleType) -> None:
    assert script.single_row(b"a,b\n1,2\n", "thing") == {"a": "1", "b": "2"}
    with pytest.raises(
        script.ExtractionError, match="expected exactly one thing row, got 0"
    ):
        script.single_row(b"a,b\n", "thing")
    with pytest.raises(script.ExtractionError, match="got 2"):
        script.single_row(b"a,b\n1,2\n3,4\n", "thing")
