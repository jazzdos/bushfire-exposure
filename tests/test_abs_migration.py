"""Tests for the 1301 ABS reference migration."""

import psycopg
import pytest

from fire_exposure.db import connect, migrate

POINT = "ST_SetSRID(ST_MakePoint(0, 0), 9473)"


def migrated(db_dsn: str) -> psycopg.Connection[tuple[object, ...]]:
    conn = connect(db_dsn)
    migrate(conn)
    return conn


@pytest.mark.db
def test_version_recorded(db_dsn: str) -> None:
    conn = migrated(db_dsn)
    row = conn.execute(
        "SELECT 1 FROM meta.schema_migrations WHERE version = 1301"
    ).fetchone()
    assert row is not None


@pytest.mark.db
def test_poa_code_is_text_in_both_tables(db_dsn: str) -> None:
    conn = migrated(db_dsn)
    rows = conn.execute(
        "SELECT table_name, data_type FROM information_schema.columns"
        " WHERE table_schema = 'ref' AND column_name = 'poa_code_2021'"
        " AND table_name IN ('mesh_block', 'postal_area')"
        " ORDER BY table_name"
    ).fetchall()
    assert rows == [("mesh_block", "text"), ("postal_area", "text")]


@pytest.mark.db
@pytest.mark.parametrize("table", ["mesh_block", "postal_area"])
def test_geom_srid_and_gist_index(db_dsn: str, table: str) -> None:
    conn = migrated(db_dsn)
    srid = conn.execute("SELECT Find_SRID('ref', %s, 'geom')", (table,)).fetchone()
    assert srid == (9473,)
    defs = [
        r[0]
        for r in conn.execute(
            "SELECT indexdef FROM pg_indexes"
            " WHERE schemaname = 'ref' AND tablename = %s",
            (table,),
        )
    ]
    assert any("USING gist" in d and "(geom)" in d for d in defs)


@pytest.mark.db
def test_point_rejected_by_multipolygon_column(db_dsn: str) -> None:
    conn = migrated(db_dsn)
    with pytest.raises(psycopg.errors.InvalidParameterValue):
        conn.execute(
            "INSERT INTO ref.postal_area (poa_code_2021, geom)"
            f" VALUES ('6000', {POINT})"
        )


@pytest.mark.db
def test_geometry_repair_rejects_unknown_layer(db_dsn: str) -> None:
    conn = migrated(db_dsn)
    insert = (
        "INSERT INTO ref.geometry_repair (layer, key, reason) VALUES (%s, 'k', 'r')"
    )
    conn.execute(insert, ("mesh_block",))
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(insert, ("x",))


@pytest.mark.db
def test_postal_area_geom_not_null(db_dsn: str) -> None:
    conn = migrated(db_dsn)
    with pytest.raises(psycopg.errors.NotNullViolation):
        conn.execute(
            "INSERT INTO ref.postal_area (poa_code_2021, geom) VALUES ('6000', NULL)"
        )


@pytest.mark.db
def test_mesh_block_geom_accepts_null(db_dsn: str) -> None:
    conn = migrated(db_dsn)
    conn.execute(
        "INSERT INTO ref.mesh_block (mb_code_2021, mb_category, state_code,"
        " dwellings, persons, poa_code_2021, geom)"
        " VALUES ('50000000000', 'Residential', '5', 0, 0, '9797', NULL)"
    )
    row = conn.execute("SELECT geom IS NULL FROM ref.mesh_block").fetchone()
    assert row == (True,)
