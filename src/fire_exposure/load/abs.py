"""Load one ASGS edition of ABS mesh blocks and postal areas into `ref`.

Inputs are the Mesh Block and Postal Area (POA) boundary shapefiles (each a
`.shp` or a `.zip` of its component files) and the two ABS workbooks: the mesh
block counts and the mesh block to postal area allocation.

Rules:

1. One edition at a time. `ref.mesh_block`, `ref.postal_area` and
   `ref.geometry_repair` hold the latest load only; `ref.abs_edition` keeps one
   row per edition with the state and the four source digests.
2. Reloading the same edition, state and four digests is a no-op: nothing is
   staged and no table is touched.
3. The repair log is replaced on every load. A geometry that is invalid after
   reprojection is logged with its reason, then repaired with `ST_MakeValid`
   keeping only the polygon parts; a geometry still invalid or empty after the
   repair fails the load.
4. Null-geometry rules: a mesh block with no shape in the boundary file is kept
   with a NULL `geom` (its counts still matter). A postal area is loaded only
   when some counted mesh block is allocated to it and it has a shape; a
   selected code that has no shape or is absent from the shapefile (such as the
   non-spatial 9797) is reported as skipped.
5. The state comes from `areas.toml`. The mesh block layer is filtered to that
   state while it is staged; the POA layer is staged whole and selected in SQL
   by the exact codes the allocation gives the state's mesh blocks, never by a
   code prefix, so `0872` is kept.
6. Both shapefiles must carry an authoritative EPSG 7844 in `.prj` or
   `.shp.xml`. The CRS is never inferred from coordinates. The check runs
   before any database access.
7. Staging uses `ogr2ogr` into `stage.abs_mb_2021` and `stage.abs_poa_2021`
   (dropped afterwards, success or failure). The reference tables are replaced
   by TRUNCATE plus INSERT in one transaction, so a failure leaves the
   previous data intact.
"""

# Adapted from geospatial-framework/src/geoframe/crs.py (expect_epsg) at f241e1b
# Adapted from accu-tracker/src/accu_tracker/boundaries.py
# (repair_geometries) at e4ab580

from __future__ import annotations

import contextlib
import hashlib
import logging
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Final, Literal

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

from fire_exposure.db import connect
from fire_exposure.sources.abs_workbooks import read_mb_counts, read_mb_poa
from fire_exposure.sources.firms import load_areas

logger = logging.getLogger(__name__)

SOURCE_EPSG: Final = 7844
STORAGE_SRID: Final = 9473
DEFAULT_EDITION: Final = "ASGS Edition 3"
STAGE_SCHEMA: Final = "stage"
STAGE_MB_TABLE: Final = "abs_mb_2021"
STAGE_POA_TABLE: Final = "abs_poa_2021"
LOCK_KEYS: Final = (0x46455850, 0x41425300)  # ASCII 'FEXP', then 'ABS' and a zero

_STATE_CODE = re.compile(r"[0-9A-Za-z]{1,3}")
_PRJ_ROOT_AUTHORITY = re.compile(
    r'AUTHORITY\["EPSG",\s*(?:"(\d+)"|(\d+))\s*\]\s*\]\s*$'
)
_XML_WKID = re.compile(
    r"(?:<|&lt;)WKID(?:>|&gt;)\s*(\d+)\s*(?:</|&lt;/)WKID", re.IGNORECASE
)
_ZIP_SUFFIXES: Final = (".shp", ".shx", ".dbf", ".prj", ".cpg", ".shp.xml")
_DIGEST_SUFFIXES: Final = _ZIP_SUFFIXES
_CHUNK: Final = 1 << 20
_STDERR_HEAD: Final = 200
_MAX_CODES_LISTED: Final = 5
_PG_ENV: Final = {
    "host": "PGHOST",
    "hostaddr": "PGHOSTADDR",
    "port": "PGPORT",
    "user": "PGUSER",
    "password": "PGPASSWORD",
    "dbname": "PGDATABASE",
    "sslmode": "PGSSLMODE",
    "passfile": "PGPASSFILE",
    "service": "PGSERVICE",
    "connect_timeout": "PGCONNECT_TIMEOUT",
}


class AbsLoadError(Exception):
    """Base class for ABS load refusals and failures."""


class CrsMismatchError(AbsLoadError):
    """A shapefile does not declare the expected authoritative CRS."""


class OgrError(AbsLoadError):
    """ogr2ogr is missing or one of its runs failed."""


@dataclass(frozen=True, slots=True)
class AbsLoadResult:
    """What `load_abs` did and what the reference tables now hold.

    Args:
        action: `loaded`, or `unchanged` when the same files were loaded already.
        edition: The edition name.
        state_code: The ABS state code the load was filtered to.
        mesh_blocks: Rows in `ref.mesh_block`.
        mesh_blocks_null_geom: Mesh blocks with no shape.
        postal_areas_selected: Postal areas the state's mesh blocks are allocated to.
        postal_areas_loaded: Rows in `ref.postal_area`.
        postal_areas_skipped: Selected codes with no shape, sorted.
        repairs: Rows in `ref.geometry_repair`.
    """

    action: Literal["loaded", "unchanged"]
    edition: str
    state_code: str
    mesh_blocks: int
    mesh_blocks_null_geom: int
    postal_areas_selected: int
    postal_areas_loaded: int
    postal_areas_skipped: tuple[str, ...]
    repairs: int


def read_source_epsg(shp: Path) -> int | None:
    """Return the authoritative EPSG code declared beside a shapefile, or None.

    The `.prj` root CRS authority (its last one, with the code quoted or
    unquoted) wins; otherwise a WKID element
    in `<shp>.xml` (raw, CDATA or escaped) is used. LatestWKID is ignored. A
    CRS is never guessed from coordinates.
    """
    prj = shp.with_suffix(".prj")
    if prj.is_file():
        match = _PRJ_ROOT_AUTHORITY.search(prj.read_text(errors="replace").strip())
        if match is not None:
            return int(match.group(1) or match.group(2))
    xml = shp.with_name(shp.name + ".xml")
    if xml.is_file():
        found = _XML_WKID.search(xml.read_text(errors="replace"))
        if found is not None:
            return int(found.group(1))
    return None


def expect_epsg(shp: Path, epsg: int = SOURCE_EPSG) -> None:
    """Raise `CrsMismatchError` unless the shapefile declares EPSG `epsg`."""
    found = read_source_epsg(shp)
    if found is None:
        raise CrsMismatchError(
            f"{shp.name}: no authoritative CRS found in .prj or .shp.xml, "
            f"expected EPSG:{epsg}"
        )
    if found != epsg:
        raise CrsMismatchError(f"{shp.name}: CRS is EPSG:{found}, expected EPSG:{epsg}")


def _extract_zip(archive_path: Path, destination: Path) -> Path:
    """Extract the shapefile components of a zip flat into `destination`."""
    destination.mkdir(parents=True, exist_ok=True)
    seen: set[str] = set()
    try:
        with zipfile.ZipFile(archive_path) as archive:
            for info in archive.infolist():
                if info.is_dir():
                    continue
                pure = PurePosixPath(info.filename.replace("\\", "/"))
                if pure.is_absolute() or ".." in pure.parts:
                    raise AbsLoadError(
                        f"{archive_path.name}: unsafe path {info.filename!r} in zip"
                    )
                name = pure.name
                if not name.lower().endswith(_ZIP_SUFFIXES) or name.startswith("."):
                    continue
                if name in seen:
                    raise AbsLoadError(
                        f"{archive_path.name}: {name} appears more than once"
                    )
                seen.add(name)
                (destination / name).write_bytes(archive.read(info))
    except zipfile.BadZipFile as err:
        raise AbsLoadError(f"{archive_path.name}: not a readable zip") from err
    shapefiles = sorted(name for name in seen if name.lower().endswith(".shp"))
    if len(shapefiles) != 1:
        raise AbsLoadError(
            f"{archive_path.name}: expected exactly one .shp, found {len(shapefiles)}"
        )
    return destination / shapefiles[0]


def _resolve_shapefile(source: Path, destination: Path) -> Path:
    if source.suffix.lower() == ".zip":
        return _extract_zip(source, destination)
    return source


def _component(shp: Path, suffix: str) -> Path:
    if suffix == ".shp.xml":
        return shp.with_name(shp.name + ".xml")
    return shp.with_suffix(suffix)


def _file_digest(path: Path, digest: Any) -> None:
    with path.open("rb") as handle:
        while chunk := handle.read(_CHUNK):
            digest.update(chunk)


def workbook_sha256(path: Path) -> str:
    """Return the sha256 of a file, streamed."""
    digest = hashlib.sha256()
    _file_digest(path, digest)
    return digest.hexdigest()


def shapefile_sha256(shp: Path) -> str:
    """Return one sha256 over a shapefile's component files in a fixed order.

    Each present component is preceded by its suffix, so the digest of a zip's
    contents equals that of the same files unpacked.
    """
    digest = hashlib.sha256()
    for suffix in _DIGEST_SUFFIXES:
        path = _component(shp, suffix)
        if path.is_file():
            digest.update(suffix.encode())
            _file_digest(path, digest)
    return digest.hexdigest()


def ogr_environment(dsn: str) -> dict[str, str]:
    """Map a libpq DSN to PG* variables so no secret reaches a command line."""
    env: dict[str, str] = {}
    for key, value in conninfo_to_dict(dsn).items():
        name = _PG_ENV.get(key)
        if name is None:
            raise ValueError(f"DSN key {key!r} cannot be passed to ogr2ogr")
        env[name] = str(value)
    return env


def _run_ogr2ogr(
    executable: str, env: Mapping[str, str], shp: Path, table: str, where: str | None
) -> None:
    command = [
        executable,
        "-f",
        "PostgreSQL",
        "PG:",
        str(shp),
        "-overwrite",
        "-nln",
        table,
        "-lco",
        f"SCHEMA={STAGE_SCHEMA}",
        "-lco",
        "GEOMETRY_NAME=geom",
        "-lco",
        f"SRID={SOURCE_EPSG}",
        "-lco",
        "SPATIAL_INDEX=NONE",
        "-nlt",
        "PROMOTE_TO_MULTI",
    ]
    if where is not None:
        command += ["-where", where]
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            env={**os.environ, **env},
        )
    except OSError as err:
        raise OgrError(f"ogr2ogr could not be run for {shp.name}: {err}") from err
    if result.returncode != 0:
        head = result.stderr.strip()[:_STDERR_HEAD]
        raise OgrError(
            f"ogr2ogr exited with status {result.returncode} for {shp.name}: {head}"
        )


def _lock(conn: psycopg.Connection[Any], *, acquire: bool) -> None:
    function = "pg_advisory_lock" if acquire else "pg_advisory_unlock"
    conn.execute(sql.SQL("SELECT {}(%s, %s)").format(sql.SQL(function)), LOCK_KEYS)


def _summarise(
    conn: psycopg.Connection[Any],
    action: Literal["loaded", "unchanged"],
    edition: str,
    state_code: str,
) -> AbsLoadResult:
    row = conn.execute(
        "SELECT count(*), count(*) FILTER (WHERE geom IS NULL) FROM ref.mesh_block"
    ).fetchone()
    assert row is not None
    selected = {r[0] for r in conn.execute("SELECT poa_code_2021 FROM ref.mesh_block")}
    loaded = {r[0] for r in conn.execute("SELECT poa_code_2021 FROM ref.postal_area")}
    repairs = conn.execute("SELECT count(*) FROM ref.geometry_repair").fetchone()
    assert repairs is not None
    return AbsLoadResult(
        action=action,
        edition=edition,
        state_code=state_code,
        mesh_blocks=row[0],
        mesh_blocks_null_geom=row[1],
        postal_areas_selected=len(selected),
        postal_areas_loaded=len(loaded),
        postal_areas_skipped=tuple(sorted(selected - loaded)),
        repairs=repairs[0],
    )


def _is_loaded(
    conn: psycopg.Connection[Any],
    edition: str,
    state_code: str,
    digests: tuple[str, str, str, str],
) -> bool:
    # The reference tables hold only the latest load, so only the most recent
    # edition row says what they contain.
    row = conn.execute(
        "SELECT edition, state_code, mb_sha256, poa_sha256, counts_sha256,"
        " allocation_sha256 FROM ref.abs_edition"
        " ORDER BY loaded_at DESC, edition LIMIT 1"
    ).fetchone()
    return row is not None and tuple(row) == (edition, state_code, *digests)


def _stage(
    conn: psycopg.Connection[Any],
    executable: str,
    env: Mapping[str, str],
    mb_shp: Path,
    poa_shp: Path,
    state_code: str,
) -> set[str]:
    """Stage both layers and return the staged mesh block codes."""
    where = f"STE_CODE21 = '{state_code}'"
    _run_ogr2ogr(executable, env, mb_shp, STAGE_MB_TABLE, where)
    _run_ogr2ogr(executable, env, poa_shp, STAGE_POA_TABLE, None)
    query = sql.SQL("SELECT mb_code21 FROM {}").format(
        sql.Identifier(STAGE_SCHEMA, STAGE_MB_TABLE)
    )
    return {r[0] for r in conn.execute(query)}


def _replace_reference_data(
    conn: psycopg.Connection[Any],
    *,
    rows: list[tuple[str, str, int, int, str]],
    selected_poa: list[str],
    edition: str,
    state_code: str,
    digests: tuple[str, str, str, str],
) -> None:
    mb_stage = sql.Identifier(STAGE_SCHEMA, STAGE_MB_TABLE)
    poa_stage = sql.Identifier(STAGE_SCHEMA, STAGE_POA_TABLE)
    with conn.transaction():
        conn.execute(
            "CREATE TEMP TABLE abs_counts (mb_code_2021 text, mb_category text,"
            " dwellings integer, persons integer, poa_code_2021 text)"
            " ON COMMIT DROP"
        )
        with conn.cursor() as cursor:
            with cursor.copy("COPY abs_counts FROM STDIN") as copy:
                for row in rows:
                    copy.write_row(row)
        conn.execute(
            "CREATE TEMP TABLE abs_geom (layer text, key text, g geometry)"
            " ON COMMIT DROP"
        )
        conn.execute(
            sql.SQL(
                "INSERT INTO abs_geom SELECT 'mesh_block', mb_code21,"
                " ST_Transform(geom, %s::integer) FROM {} WHERE geom IS NOT NULL"
                " AND NOT ST_IsEmpty(geom)"
            ).format(mb_stage),
            (STORAGE_SRID,),
        )
        conn.execute(
            sql.SQL(
                "INSERT INTO abs_geom SELECT 'postal_area', poa_code21,"
                " ST_Transform(geom, %s::integer) FROM {} WHERE poa_code21 = ANY(%s)"
                " AND geom IS NOT NULL AND NOT ST_IsEmpty(geom)"
            ).format(poa_stage),
            (STORAGE_SRID, selected_poa),
        )
        conn.execute("TRUNCATE ref.mesh_block, ref.postal_area, ref.geometry_repair")
        conn.execute(
            "INSERT INTO ref.geometry_repair (layer, key, reason)"
            " SELECT layer, key, ST_IsValidReason(g) FROM abs_geom"
            " WHERE NOT ST_IsValid(g)"
        )
        conn.execute(
            "UPDATE abs_geom SET g = ST_CollectionExtract(ST_MakeValid(g), 3)"
            " WHERE NOT ST_IsValid(g)"
        )
        still_bad = conn.execute(
            "SELECT layer, key FROM abs_geom WHERE NOT ST_IsValid(g) OR ST_IsEmpty(g)"
            " ORDER BY layer, key LIMIT %s",
            (_MAX_CODES_LISTED,),
        ).fetchall()
        if still_bad:
            listed = ", ".join(f"{layer}:{key}" for layer, key in still_bad)
            raise AbsLoadError(
                f"geometry still invalid or empty after repair: {listed}"
            )
        conn.execute(
            "INSERT INTO ref.postal_area (poa_code_2021, geom)"
            " SELECT key, ST_Multi(g) FROM abs_geom WHERE layer = 'postal_area'"
        )
        conn.execute(
            "INSERT INTO ref.mesh_block (mb_code_2021, mb_category, state_code,"
            " dwellings, persons, poa_code_2021, geom)"
            " SELECT c.mb_code_2021, c.mb_category, %s, c.dwellings, c.persons,"
            " c.poa_code_2021, ST_Multi(g.g) FROM abs_counts c"
            " LEFT JOIN abs_geom g ON g.layer = 'mesh_block'"
            " AND g.key = c.mb_code_2021",
            (state_code,),
        )
        conn.execute(
            "INSERT INTO ref.abs_edition (edition, state_code, mb_sha256,"
            " poa_sha256, counts_sha256, allocation_sha256)"
            " VALUES (%s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (edition) DO UPDATE SET state_code = excluded.state_code,"
            " mb_sha256 = excluded.mb_sha256, poa_sha256 = excluded.poa_sha256,"
            " counts_sha256 = excluded.counts_sha256,"
            " allocation_sha256 = excluded.allocation_sha256, loaded_at = now()",
            (edition, state_code, *digests),
        )


def _describe(codes: list[str]) -> str:
    listed = ", ".join(codes[:_MAX_CODES_LISTED])
    more = "" if len(codes) <= _MAX_CODES_LISTED else ", ..."
    return f"{len(codes)} mesh blocks (first {listed}{more})"


@contextlib.contextmanager
def _workspace(workdir: Path | None) -> Iterator[Path]:
    # Always a fresh per-run directory, so files left by an earlier
    # extraction can never be mistaken for part of this run's inputs.
    if workdir is not None:
        workdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="abs-load-", dir=workdir) as scratch:
        yield Path(scratch)


def load_abs(
    dsn: str,
    *,
    area_key: str = "wa",
    mb_shapefile: Path,
    poa_shapefile: Path,
    counts_workbook: Path,
    allocation_workbook: Path,
    edition: str = DEFAULT_EDITION,
    workdir: Path | None = None,
    ogr2ogr: str | None = None,
) -> AbsLoadResult:
    """Load the ABS reference tables for one area; see the module docstring.

    Args:
        dsn: Database connection string.
        area_key: Key of the area in areas.toml, which supplies the state code.
        mb_shapefile: Mesh Block `.shp` or `.zip`.
        poa_shapefile: Postal Area `.shp` or `.zip`.
        counts_workbook: Mesh Block counts workbook.
        allocation_workbook: Mesh Block to Postal Area allocation workbook.
        edition: Name recorded in `ref.abs_edition`.
        workdir: Where zips are extracted; a temporary directory when omitted.
        ogr2ogr: Path or name of the ogr2ogr executable; found on PATH by default.

    Raises:
        AbsLoadError: Any refusal. CrsMismatchError and OgrError are subclasses.
    """
    areas = load_areas()
    if area_key not in areas:
        raise AbsLoadError(f"unknown area {area_key!r}; known: {sorted(areas)}")
    state_code = areas[area_key].abs_state_code
    if _STATE_CODE.fullmatch(state_code) is None:
        raise AbsLoadError(f"area {area_key!r} has an invalid ABS state code")

    with _workspace(workdir) as scratch:
        mb_shp = _resolve_shapefile(mb_shapefile, scratch / "mb")
        poa_shp = _resolve_shapefile(poa_shapefile, scratch / "poa")
        digests = (
            shapefile_sha256(mb_shp),
            shapefile_sha256(poa_shp),
            workbook_sha256(counts_workbook),
            workbook_sha256(allocation_workbook),
        )
        expect_epsg(mb_shp)
        expect_epsg(poa_shp)

        counts = read_mb_counts(counts_workbook, state_code)
        allocation = read_mb_poa(allocation_workbook)
        unallocated = [
            c.mb_code_2021 for c in counts if c.mb_code_2021 not in allocation
        ]
        if unallocated:
            raise AbsLoadError(
                f"{_describe(unallocated)} have no postal area allocation"
            )
        rows = [
            (
                c.mb_code_2021,
                c.mb_category,
                c.dwellings,
                c.persons,
                allocation[c.mb_code_2021],
            )
            for c in counts
        ]
        selected_poa = sorted({row[4] for row in rows})

        conn = connect(dsn)
        try:
            _lock(conn, acquire=True)
            try:
                if _is_loaded(conn, edition, state_code, digests):
                    logger.info("ABS edition %s is already loaded", edition)
                    return _summarise(conn, "unchanged", edition, state_code)
                executable = shutil.which(ogr2ogr or "ogr2ogr")
                if executable is None:
                    raise OgrError(
                        "ogr2ogr not found; install GDAL (brew install gdal)"
                    )
                env = ogr_environment(dsn)
                conn.execute(
                    sql.SQL("CREATE SCHEMA IF NOT EXISTS {}").format(
                        sql.Identifier(STAGE_SCHEMA)
                    )
                )
                try:
                    staged = _stage(conn, executable, env, mb_shp, poa_shp, state_code)
                    extra = sorted(staged - {row[0] for row in rows})
                    if extra:
                        raise AbsLoadError(
                            f"{_describe(extra)} are in the boundary file but "
                            "not in the counts workbook"
                        )
                    _replace_reference_data(
                        conn,
                        rows=rows,
                        selected_poa=selected_poa,
                        edition=edition,
                        state_code=state_code,
                        digests=digests,
                    )
                finally:
                    for table in (STAGE_MB_TABLE, STAGE_POA_TABLE):
                        conn.execute(
                            sql.SQL("DROP TABLE IF EXISTS {}").format(
                                sql.Identifier(STAGE_SCHEMA, table)
                            )
                        )
                result = _summarise(conn, "loaded", edition, state_code)
            finally:
                _lock(conn, acquire=False)
        finally:
            conn.close()
        logger.info(
            "loaded ABS %s: %d mesh blocks, %d postal areas",
            edition,
            result.mesh_blocks,
            result.postal_areas_loaded,
        )
        return result
