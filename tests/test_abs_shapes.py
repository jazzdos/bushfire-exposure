"""Tests for the synthetic ABS shapefile fixtures (no database).

The tests fail, never skip, when ogr2ogr is missing, the same way the OSM
tests fail when osmium-tool is missing.
"""

import csv
import importlib.util
import io
import shutil
import subprocess
from pathlib import Path
from types import ModuleType

import pytest

FIXTURES = Path(__file__).parent / "fixtures" / "abs"
SHP_DIR = FIXTURES / "shp"
MB_SHP = SHP_DIR / "mb" / "MB_2021_AUST_GDA2020.shp"
POA_SHP = SHP_DIR / "poa" / "POA_2021_AUST_GDA2020.shp"

MB_AUTHORITY_TAIL = 'AUTHORITY["EPSG","7844"]]'


def _load_generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "make_shapes", FIXTURES / "make_shapes.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


GENERATOR = _load_generator()


def require_gdal_tool(name: str) -> str:
    """Return a GDAL CLI path, failing the test when GDAL is not installed."""
    path = shutil.which(name)
    if path is None:
        pytest.fail(f"{name} is not installed; run: brew install gdal", pytrace=False)
    return path


def dump(shp: Path) -> list[dict[str, str]]:
    """Return the attribute and WKT rows of a shapefile, null shapes as ''."""
    result = subprocess.run(
        [
            require_gdal_tool("ogr2ogr"),
            "-f",
            "CSV",
            "/vsistdout/",
            str(shp),
            "-lco",
            "GEOMETRY=AS_WKT",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    return list(csv.DictReader(io.StringIO(result.stdout)))


def test_mesh_block_layer_has_expected_fields_and_rows() -> None:
    rows = dump(MB_SHP)
    assert list(rows[0]) == [
        "WKT",
        "MB_CODE21",
        "MB_CAT21",
        "STE_CODE21",
        "AREASQKM21",
    ]
    assert [(r["MB_CODE21"], r["MB_CAT21"], r["STE_CODE21"]) for r in rows] == [
        (code, category, state) for code, category, state, _, _ in GENERATOR.MB_ROWS
    ]
    wa = [(r["MB_CODE21"], r["MB_CAT21"]) for r in rows if r["STE_CODE21"] == "5"]
    assert wa == [
        ("50000010000", "Residential"),
        ("50000020000", "Residential"),
        ("50000030000", "Commercial"),
        ("50000040000", "Parkland"),
    ]
    null_shapes = [r["MB_CODE21"] for r in rows if not r["WKT"]]
    assert null_shapes == ["50000040000"]


def test_mesh_block_layer_keeps_bow_tie_and_field_widths() -> None:
    info = subprocess.run(
        [require_gdal_tool("ogrinfo"), "-al", "-so", str(MB_SHP)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert "MB_CODE21: String (11.0)" in info
    assert "STE_CODE21: String (1.0)" in info
    bow_tie = next(r for r in dump(MB_SHP) if r["MB_CODE21"] == "50000020000")
    assert bow_tie["WKT"].startswith("POLYGON")
    assert "121.4 -30.7" in bow_tie["WKT"]


def test_poa_layer_has_expected_fields_and_rows() -> None:
    rows = dump(POA_SHP)
    assert list(rows[0]) == ["WKT", "POA_CODE21", "POA_NAME21", "AREASQKM21"]
    assert [(r["POA_CODE21"], r["POA_NAME21"]) for r in rows] == [
        ("0872", "0872"),
        ("6430", "6430"),
        ("9797", "Migratory - Offshore - Shipping (WA)"),
    ]
    assert [r["POA_CODE21"] for r in rows if not r["WKT"]] == ["9797"]


@pytest.mark.parametrize("shp", [MB_SHP, POA_SHP], ids=["mb", "poa"])
def test_regenerating_matches_committed_dump(tmp_path: Path, shp: Path) -> None:
    mb, poa = GENERATOR.write_fixtures(tmp_path)
    regenerated = mb if shp == MB_SHP else poa
    assert regenerated.parent.parent == tmp_path
    assert dump(regenerated) == dump(shp)


def test_mesh_block_prj_ends_with_authority_clause() -> None:
    prj = MB_SHP.with_suffix(".prj").read_text().strip()
    assert prj.endswith(MB_AUTHORITY_TAIL)


def test_poa_prj_has_no_authority_and_sidecar_names_wkid() -> None:
    prj = POA_SHP.with_suffix(".prj").read_text().strip()
    assert prj.startswith('GEOGCS["GCS_GDA2020"')
    assert 'AUTHORITY["EPSG"' not in prj[-60:]
    xml = POA_SHP.with_suffix(".shp.xml").read_text()
    assert "<WKID>7844</WKID>" in xml
