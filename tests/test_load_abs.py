"""Tests for the ABS reference loader, run against the synthetic fixtures."""

from __future__ import annotations

import importlib.util
import shutil
import zipfile
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any

import psycopg
import pytest
from psycopg import sql

from fire_exposure.db import connect, migrate
from fire_exposure.load import abs as abs_load
from fire_exposure.load.abs import (
    AbsLoadError,
    CrsMismatchError,
    OgrError,
    expect_epsg,
    load_abs,
    read_source_epsg,
)
from fire_exposure.sources.abs_workbooks import read_mb_counts, read_mb_poa

FIXTURES = Path(__file__).parent / "fixtures" / "abs"
SHP_DIR = FIXTURES / "shp"
MB_NAME = "MB_2021_AUST_GDA2020"
POA_NAME = "POA_2021_AUST_GDA2020"
WGS84_PRJ = (
    'GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137,'
    '298.257223563]],PRIMEM["Greenwich",0],UNIT["Degree",0.0174532925199433],'
    'AUTHORITY["EPSG","4326"]]'
)
# Exact text of the .prj files in the landed ABS 2021 GDA2020 zips. The mesh
# block root authority code is unquoted; the Postal Area .prj has no authority
# and relies on its .shp.xml WKID.
REAL_MB_PRJ = (
    'GEOGCS["GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,'
    '298.257222101]],PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433],AUTHORITY["EPSG",7844]]'
)
REAL_POA_PRJ = (
    'GEOGCS["GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,'
    '298.257222101]],PRIMEM["Greenwich",0.0],'
    'UNIT["Degree",0.0174532925199433]]'
)
GDA94_XML = (
    "<metadata><Esri><DataProperties><coordRef><peXml><![CDATA["
    "<GeographicCoordinateSystem><WKID>4283</WKID><LatestWKID>7844"
    "</LatestWKID></GeographicCoordinateSystem>]]></peXml></coordRef>"
    "</DataProperties></Esri></metadata>\n"
)
REF_TABLES = ("abs_edition", "mesh_block", "postal_area", "geometry_repair")
DIGEST_COLUMNS = "mb_sha256, poa_sha256, counts_sha256, allocation_sha256"


def _load_generator(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, FIXTURES / f"{name}.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


WORKBOOKS = _load_generator("make_workbooks")


def fixture_args(shp_root: Path = SHP_DIR, **override: Any) -> dict[str, Any]:
    """Keyword arguments for `load_abs` that use the committed fixtures."""
    args: dict[str, Any] = {
        "mb_shapefile": shp_root / "mb" / f"{MB_NAME}.shp",
        "poa_shapefile": shp_root / "poa" / f"{POA_NAME}.shp",
        "counts_workbook": FIXTURES / "abs_mb_counts_2021.xlsx",
        "allocation_workbook": FIXTURES / "abs_mb_poa_2021.xlsx",
    }
    args.update(override)
    return args


def prepared(db_dsn: str) -> psycopg.Connection[Any]:
    conn = connect(db_dsn)
    migrate(conn)
    return conn


def table_checksum(conn: psycopg.Connection[Any], table: str, key: str) -> str:
    query = sql.SQL(
        "SELECT md5(coalesce(string_agg(t::text, '|' ORDER BY {key}), '')) "
        "FROM {table} t"
    ).format(key=sql.Identifier(key), table=sql.Identifier("ref", table))
    row = conn.execute(query).fetchone()
    assert row is not None
    return str(row[0])


def row_count(conn: psycopg.Connection[Any], table: str) -> int:
    query = sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier("ref", table))
    row = conn.execute(query).fetchone()
    assert row is not None
    return int(row[0])


def assert_nothing_written(conn: psycopg.Connection[Any]) -> None:
    for table in REF_TABLES:
        assert row_count(conn, table) == 0, table
    assert conn.execute("SELECT to_regnamespace('stage')").fetchone() == (None,)


def copy_shapes(tmp_path: Path) -> Path:
    root = tmp_path / "shp"
    shutil.copytree(SHP_DIR, root)
    return root


def write_reduced_allocation(path: Path) -> None:
    original = list(WORKBOOKS.ALLOCATION_ROWS)
    WORKBOOKS.ALLOCATION_ROWS[:] = original[:-1]
    try:
        WORKBOOKS.write_allocation_workbook(path)
    finally:
        WORKBOOKS.ALLOCATION_ROWS[:] = original


def write_reduced_counts(path: Path) -> None:
    original = list(WORKBOOKS.WA_ROWS)
    WORKBOOKS.WA_ROWS[:] = original[:-1]
    try:
        WORKBOOKS.write_counts_workbook(path)
    finally:
        WORKBOOKS.WA_ROWS[:] = original


# ---- non-database unit tests -------------------------------------------------


def test_read_source_epsg_reads_prj_authority() -> None:
    assert read_source_epsg(SHP_DIR / "mb" / f"{MB_NAME}.shp") == 7844


def test_read_source_epsg_falls_back_to_cdata_shp_xml() -> None:
    assert read_source_epsg(SHP_DIR / "poa" / f"{POA_NAME}.shp") == 7844


def test_read_source_epsg_reads_escaped_pexml(tmp_path: Path) -> None:
    (tmp_path / "a.prj").write_text('GEOGCS["x"]')
    (tmp_path / "a.shp.xml").write_text(
        "<m><peXml>&lt;G&gt;&lt;wkid&gt;4283&lt;/wkid&gt;&lt;LatestWKID&gt;7844"
        "&lt;/LatestWKID&gt;&lt;/G&gt;</peXml></m>"
    )
    assert read_source_epsg(tmp_path / "a.shp") == 4283


def test_read_source_epsg_is_none_without_authority_or_xml(tmp_path: Path) -> None:
    (tmp_path / "a.prj").write_text('GEOGCS["x"]')
    assert read_source_epsg(tmp_path / "a.shp") is None


def test_read_source_epsg_ignores_latest_wkid(tmp_path: Path) -> None:
    (tmp_path / "a.shp.xml").write_text("<a><LatestWKID>7844</LatestWKID></a>")
    assert read_source_epsg(tmp_path / "a.shp") is None


def test_read_source_epsg_takes_the_last_authority_as_root(tmp_path: Path) -> None:
    (tmp_path / "a.prj").write_text(WGS84_PRJ)
    assert read_source_epsg(tmp_path / "a.shp") == 4326


def test_read_source_epsg_reads_the_unquoted_real_mesh_block_prj(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.prj").write_text(REAL_MB_PRJ)
    assert read_source_epsg(tmp_path / "a.shp") == 7844


@pytest.mark.parametrize(
    "text",
    [REAL_MB_PRJ + "\n", REAL_MB_PRJ.replace('"EPSG",7844]]', '"EPSG", 7844] ]')],
)
def test_read_source_epsg_tolerates_whitespace_around_an_unquoted_code(
    tmp_path: Path, text: str
) -> None:
    (tmp_path / "a.prj").write_text(text)
    assert read_source_epsg(tmp_path / "a.shp") == 7844


def test_unquoted_root_authority_of_another_crs_fails_the_check(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.prj").write_text(REAL_MB_PRJ.replace("7844", "4326"))
    assert read_source_epsg(tmp_path / "a.shp") == 4326
    with pytest.raises(CrsMismatchError, match="EPSG:4326"):
        expect_epsg(tmp_path / "a.shp")


def test_read_source_epsg_ignores_an_unquoted_authority_that_is_not_the_root(
    tmp_path: Path,
) -> None:
    (tmp_path / "a.prj").write_text(
        'GEOGCS["x",AUTHORITY["EPSG",7019],PRIMEM["Greenwich",0.0]]'
    )
    assert read_source_epsg(tmp_path / "a.shp") is None


def test_real_poa_prj_takes_its_crs_from_the_escaped_shp_xml(tmp_path: Path) -> None:
    (tmp_path / "a.prj").write_text(REAL_POA_PRJ)
    (tmp_path / "a.shp.xml").write_text(
        "<m><peXml>&lt;G&gt;&lt;WKID&gt;7844&lt;/WKID&gt;"
        "&lt;LatestWKID&gt;7844&lt;/LatestWKID&gt;&lt;/G&gt;</peXml></m>"
    )
    assert read_source_epsg(tmp_path / "a.shp") == 7844


def test_expect_epsg_names_file_and_found_code(tmp_path: Path) -> None:
    (tmp_path / "a.prj").write_text(WGS84_PRJ)
    with pytest.raises(CrsMismatchError, match=r"a\.shp.*4326"):
        expect_epsg(tmp_path / "a.shp")


def test_expect_epsg_reports_missing_crs(tmp_path: Path) -> None:
    with pytest.raises(CrsMismatchError, match="no authoritative CRS found"):
        expect_epsg(tmp_path / "a.shp")


def test_state_code_literal_is_absent_from_sql_and_loader() -> None:
    sql_dir = Path(abs_load.__file__).resolve().parents[1] / "sql"
    files = [Path(abs_load.__file__), *(p for p in sql_dir.rglob("*") if p.is_file())]
    assert files
    for path in files:
        assert "'5'" not in path.read_text(), path


# ---- database tests ----------------------------------------------------------


@pytest.mark.db
def test_load_fixture_keeps_wa_rows_and_drops_other_states(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    result = load_abs(db_dsn, **fixture_args())
    assert result.action == "loaded"
    assert row_count(conn, "mesh_block") == 4
    assert row_count(conn, "postal_area") == 2
    mesh_blocks = {
        r[0] for r in conn.execute("SELECT mb_code_2021 FROM ref.mesh_block")
    }
    postal_areas = {
        r[0] for r in conn.execute("SELECT poa_code_2021 FROM ref.postal_area")
    }
    assert "20000010000" not in mesh_blocks
    assert postal_areas == {"0872", "6430"}
    assert result.mesh_blocks == 4
    assert result.postal_areas_selected == 3
    assert result.postal_areas_loaded == 2
    assert result.postal_areas_skipped == ("9797",)
    assert result.state_code == "5"
    assert result.edition == "ASGS Edition 3"
    assert result.repairs == 1
    edition_rows = conn.execute("SELECT edition, state_code FROM ref.abs_edition")
    assert edition_rows.fetchall() == [("ASGS Edition 3", "5")]


@pytest.mark.db
def test_load_keeps_leading_zero_and_text_postal_codes(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    load_abs(db_dsn, **fixture_args())
    assert conn.execute(
        "SELECT count(*) FROM ref.postal_area WHERE poa_code_2021 = '0872'"
    ).fetchone() == (1,)
    rows = conn.execute(
        "SELECT table_name, data_type FROM information_schema.columns"
        " WHERE table_schema = 'ref' AND column_name = 'poa_code_2021'"
        " AND table_name IN ('mesh_block', 'postal_area') ORDER BY table_name"
    ).fetchall()
    assert rows == [("mesh_block", "text"), ("postal_area", "text")]


@pytest.mark.db
def test_load_stores_workbook_counts_and_allocation(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    load_abs(db_dsn, **fixture_args())
    counts = read_mb_counts(FIXTURES / "abs_mb_counts_2021.xlsx", "5")
    allocation = read_mb_poa(FIXTURES / "abs_mb_poa_2021.xlsx")
    expected = {
        c.mb_code_2021: (
            c.mb_category,
            c.dwellings,
            c.persons,
            allocation[c.mb_code_2021],
        )
        for c in counts
    }
    rows = conn.execute(
        "SELECT mb_code_2021, mb_category, dwellings, persons, poa_code_2021"
        " FROM ref.mesh_block"
    ).fetchall()
    assert {r[0]: tuple(r[1:]) for r in rows} == expected
    assert len(expected) == 4


@pytest.mark.db
def test_load_stores_valid_geometry_in_storage_srid(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    result = load_abs(db_dsn, **fixture_args())
    for table in ("mesh_block", "postal_area"):
        srid = conn.execute("SELECT Find_SRID('ref', %s, 'geom')", (table,))
        assert srid.fetchone() == (9473,)
        invalid = conn.execute(
            sql.SQL(
                "SELECT count(*) FROM {} WHERE geom IS NOT NULL"
                " AND NOT ST_IsValid(geom)"
            ).format(sql.Identifier("ref", table))
        ).fetchone()
        assert invalid == (0,)
    nulls = conn.execute(
        "SELECT mb_code_2021 FROM ref.mesh_block WHERE geom IS NULL"
    ).fetchall()
    assert nulls == [("50000040000",)]
    assert result.mesh_blocks_null_geom == 1


@pytest.mark.db
def test_load_repairs_and_logs_the_bow_tie(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    load_abs(db_dsn, **fixture_args())
    rows = conn.execute("SELECT layer, key, reason FROM ref.geometry_repair").fetchall()
    assert len(rows) == 1
    layer, key, reason = rows[0]
    assert (layer, key) == ("mesh_block", "50000020000")
    assert reason
    stored = conn.execute(
        "SELECT ST_IsValid(geom), GeometryType(geom) FROM ref.mesh_block"
        " WHERE mb_code_2021 = '50000020000'"
    ).fetchone()
    assert stored == (True, "MULTIPOLYGON")


def _wgs84_mesh_block_prj(root: Path) -> None:
    (root / "mb" / f"{MB_NAME}.prj").write_text(WGS84_PRJ)


def _poa_without_crs(root: Path) -> None:
    (root / "poa" / f"{POA_NAME}.shp.xml").unlink()


def _poa_with_gda94_xml(root: Path) -> None:
    (root / "poa" / f"{POA_NAME}.shp.xml").write_text(GDA94_XML)


@pytest.mark.db
@pytest.mark.parametrize(
    "mutate",
    [_wgs84_mesh_block_prj, _poa_without_crs, _poa_with_gda94_xml],
    ids=["mb-wgs84-prj", "poa-no-crs", "poa-xml-gda94"],
)
def test_load_refuses_wrong_crs_and_writes_nothing(
    db_dsn: str, tmp_path: Path, mutate: Callable[[Path], None]
) -> None:
    conn = prepared(db_dsn)
    root = copy_shapes(tmp_path)
    mutate(root)
    with pytest.raises(CrsMismatchError):
        load_abs(db_dsn, **fixture_args(root))
    assert_nothing_written(conn)


@pytest.mark.db
def test_reload_of_same_files_changes_nothing(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    first = load_abs(db_dsn, **fixture_args())

    def snapshot() -> tuple[object, ...]:
        return (
            table_checksum(conn, "mesh_block", "mb_code_2021"),
            table_checksum(conn, "postal_area", "poa_code_2021"),
            conn.execute("SELECT loaded_at FROM ref.abs_edition").fetchone(),
        )

    before = snapshot()
    second = load_abs(db_dsn, **fixture_args())
    assert second.action == "unchanged"
    assert second.mesh_blocks == first.mesh_blocks
    assert second.mesh_blocks_null_geom == first.mesh_blocks_null_geom
    assert second.postal_areas_loaded == first.postal_areas_loaded
    assert snapshot() == before


@pytest.mark.db
def test_reload_of_an_older_edition_is_not_a_no_op(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    load_abs(db_dsn, **fixture_args())
    load_abs(db_dsn, **fixture_args(edition="ASGS Edition 4"))
    result = load_abs(db_dsn, **fixture_args())
    assert result.action == "loaded"
    assert result.mesh_blocks == 4
    latest = conn.execute(
        "SELECT edition FROM ref.abs_edition ORDER BY loaded_at DESC LIMIT 1"
    ).fetchone()
    assert latest == ("ASGS Edition 3",)
    assert row_count(conn, "mesh_block") == 4
    assert row_count(conn, "postal_area") == 2


@pytest.mark.db
def test_new_edition_replaces_data_and_keeps_one_row_per_edition(
    db_dsn: str,
) -> None:
    conn = prepared(db_dsn)
    load_abs(db_dsn, **fixture_args())
    result = load_abs(db_dsn, **fixture_args(edition="ASGS Edition 4"))
    assert result.action == "loaded"
    assert result.mesh_blocks == 4
    assert row_count(conn, "mesh_block") == 4
    assert row_count(conn, "postal_area") == 2
    editions = conn.execute("SELECT edition FROM ref.abs_edition ORDER BY 1")
    assert editions.fetchall() == [("ASGS Edition 3",), ("ASGS Edition 4",)]


@pytest.mark.db
def test_load_refuses_allocation_missing_a_counted_block(
    db_dsn: str, tmp_path: Path
) -> None:
    conn = prepared(db_dsn)
    reduced = tmp_path / "allocation.xlsx"
    write_reduced_allocation(reduced)
    with pytest.raises(AbsLoadError, match="50000040000"):
        load_abs(db_dsn, **fixture_args(allocation_workbook=reduced))
    assert_nothing_written(conn)


@pytest.mark.db
def test_load_refuses_staged_block_missing_from_counts(
    db_dsn: str, tmp_path: Path
) -> None:
    conn = prepared(db_dsn)
    reduced = tmp_path / "counts.xlsx"
    write_reduced_counts(reduced)
    with pytest.raises(AbsLoadError, match="50000040000"):
        load_abs(db_dsn, **fixture_args(counts_workbook=reduced))
    for table in REF_TABLES:
        assert row_count(conn, table) == 0, table
    staged = conn.execute(
        "SELECT count(*) FROM information_schema.tables WHERE table_schema = 'stage'"
    ).fetchone()
    assert staged == (0,)


def _zip_components(source: Path, stem: str, destination: Path) -> Path:
    with zipfile.ZipFile(destination, "w") as archive:
        for path in sorted(source.glob(f"{stem}.*")):
            archive.write(path, path.name)
    return destination


@pytest.mark.db
def test_zip_input_loads_the_same_rows_and_digests_as_unpacked(
    db_dsn: str, tmp_path: Path
) -> None:
    conn = prepared(db_dsn)
    load_abs(db_dsn, **fixture_args())
    unpacked = (
        table_checksum(conn, "mesh_block", "mb_code_2021"),
        table_checksum(conn, "postal_area", "poa_code_2021"),
    )
    digests = conn.execute(f"SELECT {DIGEST_COLUMNS} FROM ref.abs_edition").fetchone()
    mb_zip = _zip_components(SHP_DIR / "mb", MB_NAME, tmp_path / "mb.zip")
    poa_zip = _zip_components(SHP_DIR / "poa", POA_NAME, tmp_path / "poa.zip")
    result = load_abs(
        db_dsn,
        **fixture_args(
            mb_shapefile=mb_zip,
            poa_shapefile=poa_zip,
            edition="zipped",
            workdir=tmp_path / "work",
        ),
    )
    assert result.action == "loaded"
    zipped = (
        table_checksum(conn, "mesh_block", "mb_code_2021"),
        table_checksum(conn, "postal_area", "poa_code_2021"),
    )
    assert zipped == unpacked
    zipped_digests = conn.execute(
        f"SELECT {DIGEST_COLUMNS} FROM ref.abs_edition WHERE edition = 'zipped'"
    ).fetchone()
    assert zipped_digests == digests


@pytest.mark.db
def test_zip_with_unquoted_prj_and_no_shp_xml_passes_the_crs_check(
    db_dsn: str, tmp_path: Path
) -> None:
    prepared(db_dsn)
    root = copy_shapes(tmp_path)
    mb_dir = root / "mb"
    (mb_dir / f"{MB_NAME}.prj").write_text(REAL_MB_PRJ)
    assert not list(mb_dir.glob("*.shp.xml"))
    mb_zip = _zip_components(mb_dir, MB_NAME, tmp_path / "mb.zip")
    poa_zip = _zip_components(root / "poa", POA_NAME, tmp_path / "poa.zip")
    result = load_abs(
        db_dsn,
        **fixture_args(
            mb_shapefile=mb_zip, poa_shapefile=poa_zip, workdir=tmp_path / "work"
        ),
    )
    assert result.action == "loaded"
    assert result.mesh_blocks == 4


@pytest.mark.db
def test_shared_workdir_does_not_leak_files_between_runs(
    db_dsn: str, tmp_path: Path
) -> None:
    prepared(db_dsn)
    work = tmp_path / "work"
    full_poa = _zip_components(SHP_DIR / "poa", POA_NAME, tmp_path / "poa_full.zip")
    load_abs(db_dsn, **fixture_args(poa_shapefile=full_poa, workdir=work))
    # Same members minus the CRS carriers (.prj and .shp.xml).
    bare_poa = tmp_path / "poa_bare.zip"
    with zipfile.ZipFile(bare_poa, "w") as archive:
        for path in sorted((SHP_DIR / "poa").glob(f"{POA_NAME}.*")):
            if not path.name.endswith((".prj", ".shp.xml")):
                archive.write(path, path.name)
    with pytest.raises(CrsMismatchError):
        load_abs(
            db_dsn,
            **fixture_args(poa_shapefile=bare_poa, edition="bare", workdir=work),
        )


@pytest.mark.db
def test_zip_with_path_traversal_is_refused(db_dsn: str, tmp_path: Path) -> None:
    conn = prepared(db_dsn)
    bad = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad, "w") as archive:
        archive.writestr("../evil.shp", b"x")
    with pytest.raises(AbsLoadError):
        load_abs(db_dsn, **fixture_args(mb_shapefile=bad, workdir=tmp_path / "work"))
    assert_nothing_written(conn)


@pytest.mark.db
def test_missing_ogr2ogr_raises_and_writes_nothing(db_dsn: str) -> None:
    conn = prepared(db_dsn)
    with pytest.raises(OgrError):
        load_abs(db_dsn, **fixture_args(ogr2ogr="/nonexistent/ogr2ogr"))
    for table in REF_TABLES:
        assert row_count(conn, table) == 0, table


@pytest.mark.db
def test_unknown_area_key_is_refused(db_dsn: str) -> None:
    prepared(db_dsn)
    with pytest.raises(AbsLoadError, match="nowhere"):
        load_abs(db_dsn, area_key="nowhere", **fixture_args())
