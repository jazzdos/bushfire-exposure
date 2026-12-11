"""Load a filtered OSM buildings PBF into a per-version partition of `ref.building`.

Rules:

1. The input is a filtered PBF that `ref fetch-osm` registered. Its sha256 must
   equal the `filtered_sha256` of a `ref.building_version` row (the newest
   `version_id` when several match); an unregistered file is refused.
2. A version whose `row_count` is already set is loaded: the call returns
   `unchanged` with counts read from its partition and writes nothing (no
   staging, no ogr2ogr).
3. A session advisory lock serialises loads for the whole run.
4. Staging uses `ogr2ogr` into `stage.osm_building_mp` (multipolygons layer) and
   `stage.osm_building_pt` (points layer) with the shipped `osmconf.ini`, which
   adds `building` to the points attributes. Connection details reach ogr2ogr
   through PG* variables, never the command line. Staging tables are dropped
   afterwards, success or failure.
5. One transaction creates partition `ref.building_v<version_id>`, inserts the
   buildings, builds the partition's GiST index and sets `row_count`. A failure
   rolls all of it back. Old partitions are never dropped.
6. Only rows with `building` set and not `no` are loaded: osmium keeps
   referenced nodes and member ways that are not buildings themselves.
7. Points load as `('n', osm_id)`. Multipolygons load as `('r', osm_id)` for a
   relation and `('w', osm_way_id)` for a way. Geometry is stored in EPSG:9473.
8. `mb_code_2021` is the mesh block containing the building's representative
   point (`ST_PointOnSurface`), the lowest code when several touch it, and NULL
   when none does. It is set by the INSERT, never by a later UPDATE.
9. An explicit `version_id` lets an operator reload a landed file under a chosen
   id after a restore, when the mart tables name versions the empty `ref` schema
   no longer holds. A file that is registered must be registered under that id,
   or the call fails and writes nothing. An unregistered file needs an
   `extract_date` and an id no other row uses; the row is inserted with
   `UNKNOWN_SOURCE_SHA256` as its source digest, inside the lock and before
   staging, and the identity sequence moves to the highest id so a later
   `ref fetch-osm` insert cannot collide. The registration is committed before
   the load; a failed load leaves the row with a NULL `row_count` and a rerun
   with the same arguments loads it.
"""

from __future__ import annotations

import datetime
import logging
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, Literal

import psycopg
from psycopg import sql

from fire_exposure.db import connect
from fire_exposure.load.abs import OgrError, ogr_environment, workbook_sha256

logger = logging.getLogger(__name__)

STORAGE_SRID: Final = 9473
STAGE_SCHEMA: Final = "stage"
STAGE_MP_TABLE: Final = "osm_building_mp"
STAGE_PT_TABLE: Final = "osm_building_pt"
LOCK_KEYS: Final = (0x46455850, 0x424C4400)  # ASCII 'FEXP', then 'BLD' and a zero
OSMCONF: Final = Path(__file__).with_name("osmconf.ini")
_STDERR_HEAD: Final = 200
# The download digest is not recoverable after a restore; this marks a row
# registered from a landed file instead of by `ref fetch-osm`.
UNKNOWN_SOURCE_SHA256: Final = "0" * 64


class BuildingLoadError(Exception):
    """The buildings file is missing or not registered."""


@dataclass(frozen=True, slots=True)
class BuildingLoadResult:
    """What `load_buildings` did and what the version's partition holds.

    Args:
        action: `loaded`, or `unchanged` when the version was loaded already.
        version_id: The `ref.building_version` row the file belongs to.
        row_count: Rows in the version's partition.
        polygons: Rows whose geometry is not a point.
        points: Rows whose geometry is a point.
        without_mesh_block: Rows with a NULL `mb_code_2021`.
        registered: True when this call inserted the version row.
    """

    action: Literal["loaded", "unchanged"]
    version_id: int
    row_count: int
    polygons: int
    points: int
    without_mesh_block: int
    registered: bool = False


def _partition(version_id: int) -> str:
    return f"building_v{version_id}"


def _lock(conn: psycopg.Connection[Any], *, acquire: bool) -> None:
    function = "pg_advisory_lock" if acquire else "pg_advisory_unlock"
    conn.execute(sql.SQL("SELECT {}(%s, %s)").format(sql.SQL(function)), LOCK_KEYS)


def _run_ogr2ogr(
    executable: str, env: dict[str, str], pbf: Path, layer: str, table: str
) -> None:
    command = [
        executable,
        "-f",
        "PostgreSQL",
        "PG:",
        str(pbf),
        layer,
        "-overwrite",
        "-nln",
        table,
        "-lco",
        f"SCHEMA={STAGE_SCHEMA}",
        "-lco",
        "GEOMETRY_NAME=geom",
        "-lco",
        "SPATIAL_INDEX=NONE",
        "--config",
        "OSM_CONFIG_FILE",
        str(OSMCONF),
    ]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, **env},
        )
    except OSError as err:
        raise OgrError(f"ogr2ogr could not be run for layer {layer}: {err}") from err
    if result.returncode != 0:
        head = result.stderr.strip()[:_STDERR_HEAD]
        raise OgrError(
            f"ogr2ogr exited with status {result.returncode} for layer {layer}: {head}"
        )


def _summarise(
    conn: psycopg.Connection[Any],
    action: Literal["loaded", "unchanged"],
    version_id: int,
    *,
    registered: bool = False,
) -> BuildingLoadResult:
    row = conn.execute(
        sql.SQL(
            "SELECT count(*),"
            " count(*) FILTER (WHERE ST_GeometryType(geom) <> 'ST_Point'),"
            " count(*) FILTER (WHERE ST_GeometryType(geom) = 'ST_Point'),"
            " count(*) FILTER (WHERE mb_code_2021 IS NULL)"
            " FROM {}"
        ).format(sql.Identifier("ref", _partition(version_id)))
    ).fetchone()
    assert row is not None  # an aggregate query always returns a row
    return BuildingLoadResult(
        action=action,
        version_id=version_id,
        row_count=row[0],
        polygons=row[1],
        points=row[2],
        without_mesh_block=row[3],
        registered=registered,
    )


def _insert_buildings(conn: psycopg.Connection[Any], version_id: int) -> None:
    partition = sql.Identifier("ref", _partition(version_id))
    conn.execute(
        sql.SQL(
            """
            INSERT INTO {partition}
                (version_id, osm_type, osm_id, building, geom, mb_code_2021)
            SELECT {version}::integer, s.osm_type, s.osm_id, s.building, s.geom,
                   m.mb_code_2021
            FROM (
                SELECT u.osm_type, u.osm_id, u.building, u.geom,
                       ST_PointOnSurface(u.geom) AS pt
                FROM (
                    SELECT 'n'::char(1) AS osm_type, p.osm_id::bigint AS osm_id,
                           p.building, ST_Transform(p.geom, {srid}) AS geom
                    FROM {pt} p
                    WHERE p.building IS NOT NULL AND p.building <> 'no'
                    UNION ALL
                    SELECT (CASE WHEN q.osm_id IS NOT NULL
                                 THEN 'r' ELSE 'w' END)::char(1),
                           COALESCE(q.osm_id, q.osm_way_id)::bigint,
                           q.building, ST_Transform(q.geom, {srid})
                    FROM {mp} q
                    WHERE q.building IS NOT NULL AND q.building <> 'no'
                ) u
            ) s
            LEFT JOIN LATERAL (
                SELECT mb.mb_code_2021
                FROM ref.mesh_block mb
                WHERE ST_Intersects(mb.geom, s.pt)
                ORDER BY mb.mb_code_2021
                LIMIT 1
            ) m ON true
            """
        ).format(
            partition=partition,
            version=sql.Literal(version_id),
            srid=sql.Literal(STORAGE_SRID),
            pt=sql.Identifier(STAGE_SCHEMA, STAGE_PT_TABLE),
            mp=sql.Identifier(STAGE_SCHEMA, STAGE_MP_TABLE),
        )
    )


def _replace_partition(conn: psycopg.Connection[Any], version_id: int) -> None:
    name = _partition(version_id)
    with conn.transaction():
        conn.execute(
            sql.SQL(
                "CREATE TABLE {} PARTITION OF ref.building FOR VALUES IN ({})"
            ).format(sql.Identifier("ref", name), sql.Literal(version_id))
        )
        _insert_buildings(conn, version_id)
        conn.execute(
            sql.SQL("CREATE INDEX {} ON {} USING gist (geom)").format(
                sql.Identifier(f"{name}_geom_idx"), sql.Identifier("ref", name)
            )
        )
        conn.execute(
            sql.SQL(
                "UPDATE ref.building_version SET row_count ="
                " (SELECT count(*) FROM {}) WHERE version_id = {}"
            ).format(sql.Identifier("ref", name), sql.Literal(version_id))
        )


def _register_explicit(
    conn: psycopg.Connection[Any],
    *,
    pbf: Path,
    digest: str,
    version_id: int,
    extract_date: datetime.date | None,
) -> None:
    """Register an unregistered file under `version_id`, then advance the sequence."""
    if extract_date is None:
        raise BuildingLoadError(
            f"{pbf.name} is not registered in ref.building_version; "
            "pass --extract-date to register it under the given version id"
        )
    taken = conn.execute(
        "SELECT 1 FROM ref.building_version WHERE version_id = %s", (version_id,)
    ).fetchone()
    if taken is not None:
        raise BuildingLoadError(
            f"building version {version_id} already exists for a different file"
        )
    conn.execute(
        "INSERT INTO ref.building_version"
        " (version_id, extract_date, source_sha256, filtered_sha256)"
        " OVERRIDING SYSTEM VALUE VALUES (%s, %s, %s, %s)",
        (version_id, extract_date, UNKNOWN_SOURCE_SHA256, digest),
    )
    conn.execute(
        "SELECT setval(pg_get_serial_sequence('ref.building_version', 'version_id'),"
        " (SELECT max(version_id) FROM ref.building_version))"
    )


def load_buildings(
    dsn: str,
    *,
    pbf: Path,
    ogr2ogr: str | None = None,
    version_id: int | None = None,
    extract_date: datetime.date | None = None,
) -> BuildingLoadResult:
    """Load a filtered buildings PBF into `ref.building`.

    Args:
        dsn: libpq connection string of the database.
        pbf: The filtered PBF that `ref fetch-osm` produced.
        ogr2ogr: Path or name of the ogr2ogr executable; defaults to `ogr2ogr`.
        version_id: Load the file under this id. A registered file must already
            have it; an unregistered file is registered under it.
        extract_date: Extract date for a row registered by this call; required
            then, ignored otherwise.

    Raises:
        BuildingLoadError: The file is missing, or not registered and not
            registrable under `version_id`, or registered under another id.
        OgrError: ogr2ogr is missing or a layer failed to stage.
    """
    if not pbf.is_file():
        raise BuildingLoadError(f"{pbf.name} does not exist")
    digest = workbook_sha256(pbf)
    conn = connect(dsn)
    try:
        _lock(conn, acquire=True)
        try:
            row = conn.execute(
                "SELECT version_id, row_count FROM ref.building_version"
                " WHERE filtered_sha256 = %s ORDER BY version_id DESC LIMIT 1",
                (digest,),
            ).fetchone()
            registered = False
            if row is None:
                if version_id is None:
                    raise BuildingLoadError(
                        f"{pbf.name} is not registered in ref.building_version; "
                        "run `ref fetch-osm` first"
                    )
                _register_explicit(
                    conn,
                    pbf=pbf,
                    digest=digest,
                    version_id=version_id,
                    extract_date=extract_date,
                )
                registered = True
                row_count = None
            else:
                found, row_count = row
                if version_id is not None and found != version_id:
                    raise BuildingLoadError(
                        f"{pbf.name} is registered as building version {found}, "
                        f"not {version_id}"
                    )
                version_id = found
            if row_count is not None:
                logger.info("buildings version %d is already loaded", version_id)
                return _summarise(conn, "unchanged", version_id)
            executable = shutil.which(ogr2ogr or "ogr2ogr")
            if executable is None:
                raise OgrError("ogr2ogr not found; install GDAL (brew install gdal)")
            env = ogr_environment(dsn)
            conn.execute(
                sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(
                    sql.Identifier(STAGE_SCHEMA)
                )
            )
            try:
                _run_ogr2ogr(executable, env, pbf, "multipolygons", STAGE_MP_TABLE)
                _run_ogr2ogr(executable, env, pbf, "points", STAGE_PT_TABLE)
                _replace_partition(conn, version_id)
            finally:
                for table in (STAGE_MP_TABLE, STAGE_PT_TABLE):
                    conn.execute(
                        sql.SQL("DROP TABLE IF EXISTS {}").format(
                            sql.Identifier(STAGE_SCHEMA, table)
                        )
                    )
            result = _summarise(conn, "loaded", version_id, registered=registered)
        finally:
            _lock(conn, acquire=False)
    finally:
        conn.close()
    logger.info(
        "loaded buildings version %d: %d rows (%d polygons, %d points, "
        "%d without a mesh block)",
        result.version_id,
        result.row_count,
        result.polygons,
        result.points,
        result.without_mesh_block,
    )
    return result
