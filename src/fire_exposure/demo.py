"""Load the committed Wooroloo fixture into a database and run the pipeline.

The fixture holds FIRMS-shaped hotspot files and a clipped set of reference
tables (buildings, mesh blocks, Postal Areas, static heat cells). Hotspots go
through the project's own landing and load steps from a temporary landing root,
then the exposure step runs for each day. Nothing here touches the network.
"""

import contextlib
import csv
import gzip
import io
import json
import re
import tempfile
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from fire_exposure import landing, runlog
from fire_exposure.cli import hotspots
from fire_exposure.config import Paths
from fire_exposure.db import connect, migrate
from fire_exposure.exposure import compute_exposure
from fire_exposure.sources import firms

DEFAULT_SERVER_DSN = "postgresql://postgres@127.0.0.1:55432/postgres"
FIXTURE_DIR = Path(__file__).parents[2] / "tests" / "fixtures" / "golden_wooroloo"

# A constant landing stamp keeps the landed paths, and so the run, repeatable.
FIXED_AS_OF = datetime(2026, 11, 23, 0, 0, tzinfo=UTC)

DATABASE_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
FIRMS_FILE = re.compile(r"^(?P<source>[A-Z0-9_]+_SP)_(?P<day>\d{4}-\d{2}-\d{2})\.csv$")


class FixtureError(Exception):
    """The fixture directory or one of its files is missing."""


def load_manifest(fixture_dir: Path) -> dict[str, Any]:
    """Read `manifest.json` from the fixture directory."""
    path = fixture_dir / "manifest.json"
    try:
        manifest: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FixtureError(
            f"fixture file not found: {path.name} in {fixture_dir}"
        ) from None
    return manifest


def fixture_dates(manifest: dict[str, Any]) -> list[date]:
    """Every date from the manifest's first to its last, inclusive."""
    listed = sorted(date.fromisoformat(text) for text in manifest["dates"])
    span = (listed[-1] - listed[0]).days
    return [listed[0] + timedelta(days=offset) for offset in range(span + 1)]


def _read_rows(fixture_dir: Path, name: str) -> list[dict[str, str]]:
    path = fixture_dir / name
    try:
        with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
            return list(csv.DictReader(handle))
    except FileNotFoundError:
        raise FixtureError(f"fixture file not found: {name} in {fixture_dir}") from None


def _stage(
    conn: psycopg.Connection[Any], table: str, columns: list[str], rows: list[Any]
) -> None:
    """Copy `rows` into a temporary table of text columns."""
    column_sql = sql.SQL(", ").join(
        sql.SQL("{} text").format(sql.Identifier(column)) for column in columns
    )
    conn.execute(
        sql.SQL("CREATE TEMP TABLE {} ({}) ON COMMIT DROP").format(
            sql.Identifier(table), column_sql
        )
    )
    copy_sql = sql.SQL("COPY {} ({}) FROM STDIN").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(column) for column in columns),
    )
    with conn.cursor() as cur, cur.copy(copy_sql) as copy:
        for row in rows:
            copy.write_row([row[column] for column in columns])


_GEOM = "ST_SetSRID(ST_GeomFromWKB(decode({col}, 'hex')), 9473)"


def load_reference(conn: psycopg.Connection[Any], fixture_dir: Path) -> int:
    """Load the fixture's reference tables; return the building version id."""
    manifest = load_manifest(fixture_dir)
    version = manifest["building_version"]
    mesh = _read_rows(fixture_dir, "ref_mesh_block.csv.gz")
    postal = _read_rows(fixture_dir, "ref_postal_area.csv.gz")
    heat = _read_rows(fixture_dir, "ref_static_heat_source.csv.gz")
    buildings = _read_rows(fixture_dir, "ref_building.csv.gz")
    mesh_cols = [
        "mb_code_2021",
        "mb_category",
        "state_code",
        "dwellings",
        "persons",
        "poa_code_2021",
        "geom_wkb_hex",
    ]
    with conn.transaction():
        _stage(conn, "stage_mesh_block", mesh_cols, mesh)
        conn.execute(
            "INSERT INTO ref.mesh_block (mb_code_2021, mb_category, state_code, "
            "dwellings, persons, poa_code_2021, geom) "
            "SELECT mb_code_2021, mb_category, state_code, dwellings::integer, "
            "persons::integer, poa_code_2021, "
            "ST_Multi(ST_SetSRID(ST_GeomFromWKB(decode("
            "NULLIF(geom_wkb_hex, ''), 'hex')), 9473)) FROM stage_mesh_block"
        )
        _stage(conn, "stage_postal_area", ["poa_code_2021", "geom_wkb_hex"], postal)
        conn.execute(
            "INSERT INTO ref.postal_area (poa_code_2021, geom) "
            "SELECT poa_code_2021, ST_Multi(ST_SetSRID(ST_GeomFromWKB("
            "decode(geom_wkb_hex, 'hex')), 9473)) FROM stage_postal_area"
        )
        _stage(conn, "stage_heat", ["cell_id", "reason", "geom_wkb_hex"], heat)
        conn.execute(
            "INSERT INTO ref.static_heat_source (cell_id, geom, reason) "
            "SELECT cell_id, ST_SetSRID(ST_GeomFromWKB(decode(geom_wkb_hex, "
            "'hex')), 9473), reason FROM stage_heat"
        )
        row = conn.execute(
            "INSERT INTO ref.building_version (extract_date, source_sha256, "
            "filtered_sha256) VALUES (%s, %s, %s) RETURNING version_id",
            (
                version["extract_date"],
                version["source_sha256"],
                version["filtered_sha256"],
            ),
        ).fetchone()
        assert row is not None
        version_id: int = row[0]
        part = sql.Identifier("ref", f"building_v{version_id}")
        conn.execute(
            sql.SQL(
                "CREATE TABLE {} PARTITION OF ref.building FOR VALUES IN ({})"
            ).format(part, sql.Literal(version_id))
        )
        conn.execute(
            sql.SQL("CREATE INDEX {} ON {} USING gist (geom)").format(
                sql.Identifier(f"building_v{version_id}_geom_gist"), part
            )
        )
        _stage(
            conn,
            "stage_building",
            ["osm_type", "osm_id", "building", "mb_code_2021", "geom_wkb_hex"],
            buildings,
        )
        conn.execute(
            "INSERT INTO ref.building (version_id, osm_type, osm_id, building, "
            "geom, mb_code_2021) SELECT %s, osm_type, osm_id::bigint, building, "
            "ST_SetSRID(ST_GeomFromWKB(decode(geom_wkb_hex, 'hex')), 9473), "
            "NULLIF(mb_code_2021, '') FROM stage_building",
            (version_id,),
        )
        conn.execute(
            "UPDATE ref.building_version SET row_count = "
            "(SELECT count(*) FROM ref.building WHERE version_id = %s) "
            "WHERE version_id = %s",
            (version_id, version_id),
        )
    return version_id


def land_firms(
    conn: psycopg.Connection[Any],
    fixture_dir: Path,
    paths: Paths,
    run_id: str | None,
) -> dict[date, tuple[str, ...]]:
    """Land each fixture FIRMS file and log it; return sensors landed per day."""
    firms_dir = fixture_dir / "firms"
    if not firms_dir.is_dir():
        raise FixtureError(f"fixture directory not found: {firms_dir.name}")
    sensors: dict[date, list[str]] = {}
    for path in sorted(firms_dir.iterdir()):
        match = FIRMS_FILE.match(path.name)
        if match is None:
            continue
        source = match["source"]
        landed = landing.store_raw(
            "firms_" + source.lower(),
            FIXED_AS_OF,
            path.name,
            path.read_bytes(),
            paths=paths,
        )
        landing.record_fetch(
            conn,
            url=f"fixture://golden_wooroloo/{path.name}",
            landed=landed,
            fetched_at=FIXED_AS_OF,
            run_id=run_id,
        )
        day = date.fromisoformat(match["day"])
        sensors.setdefault(day, []).append(source.removesuffix("_SP"))
    return {day: tuple(names) for day, names in sensors.items()}


def run_pipeline(dsn: str, fixture_dir: Path = FIXTURE_DIR) -> list[date]:
    """Load the fixture into a migrated database and compute every day."""
    manifest = load_manifest(fixture_dir)
    days = fixture_dates(manifest)
    area = firms.load_areas()["wa"]
    conn = connect(dsn)
    try:
        version_id = load_reference(conn, fixture_dir)
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            paths = Paths(data_root=root / "data", log_root=root / "logs")
            landed = land_firms(conn, fixture_dir, paths, None)
            for day in days:
                run = runlog.start(conn, "manual", day)
                sensors = landed.get(day, ())
                try:
                    if sensors:
                        request = hotspots.Request(
                            day=day,
                            area=area,
                            sensors=sensors,
                            dsn=dsn,
                            key=None,
                            allow_empty=False,
                            explicit_sensors=True,
                        )
                        with (
                            runlog.step(run, "hotspots"),
                            contextlib.redirect_stdout(io.StringIO()),
                        ):
                            hotspots.load_landed(conn, run, request, paths)
                    with runlog.step(run, "exposure"):
                        compute_exposure(conn, run, day, building_version_id=version_id)
                    runlog.finish(conn, run)
                except Exception:
                    with contextlib.suppress(Exception):
                        runlog.fail(conn, run)
                    raise
    finally:
        conn.close()
    return days


def build_database(
    server_dsn: str,
    database: str,
    fixture_dir: Path = FIXTURE_DIR,
    *,
    recreate: bool = True,
) -> str:
    """Create `database` on the server, migrate it and return its DSN.

    The caller runs `run_pipeline` on the returned DSN.
    """
    if not DATABASE_NAME.match(database):
        raise ValueError(
            f"invalid --database {database!r}; use lower-case letters, digits "
            "and underscores, starting with a letter or underscore"
        )
    ident = sql.Identifier(database)
    with psycopg.connect(server_dsn, autocommit=True) as admin:
        if recreate:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(ident)
            )
        admin.execute(sql.SQL("CREATE DATABASE {}").format(ident))
    dsn = make_conninfo(server_dsn, dbname=database)
    with contextlib.closing(connect(dsn)) as conn:
        migrate(conn)
    return dsn


def exposed_rows(dsn: str) -> list[tuple[date, str, int, int, int]]:
    """Default-profile rows with at least one exposed building."""
    with contextlib.closing(connect(dsn)) as conn:
        rows = conn.execute(
            "SELECT utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots "
            "FROM mart.exposure_daily WHERE filter_profile = 'default' "
            "AND buildings_exposed > 0 ORDER BY utc_date, poa_code_2021, radius_m"
        ).fetchall()
    return [(r[0], r[1], r[2], r[3], r[4]) for r in rows]


def snapshot(dsn: str) -> dict[str, Any]:
    """A JSON-serialisable view of the mart, history and slices, without clocks."""
    with contextlib.closing(connect(dsn)) as conn:
        daily = conn.execute(
            "SELECT utc_date, poa_code_2021, radius_m, building_version_id, "
            "filter_profile, buildings_exposed, hotspots, abs_dwellings_exposed, "
            "osm_buildings_per_dwelling FROM mart.exposure_daily "
            "ORDER BY utc_date, filter_profile, building_version_id, "
            "poa_code_2021, radius_m"
        ).fetchall()
        history = conn.execute(
            "SELECT utc_date, filter_profile, version_no, row_count "
            "FROM mart.exposure_history_version "
            "ORDER BY utc_date, filter_profile, version_no"
        ).fetchall()
        slices = conn.execute(
            "SELECT sensor, utc_date, product, source, version, row_count "
            "FROM core.hotspot_slice ORDER BY sensor, utc_date"
        ).fetchall()
    return {
        "exposure_daily": [
            {
                "utc_date": r[0].isoformat(),
                "poa_code_2021": r[1],
                "radius_m": r[2],
                "building_version_id": r[3],
                "filter_profile": r[4],
                "buildings_exposed": r[5],
                "hotspots": r[6],
                "abs_dwellings_exposed": round(r[7], 6),
                "osm_buildings_per_dwelling": None if r[8] is None else round(r[8], 6),
            }
            for r in daily
        ],
        "history": [
            {
                "utc_date": r[0].isoformat(),
                "filter_profile": r[1],
                "version_no": r[2],
                "row_count": r[3],
            }
            for r in history
        ],
        "slices": [
            {
                "sensor": r[0],
                "utc_date": r[1].isoformat(),
                "product": r[2],
                "source": r[3],
                "version": r[4],
                "row_count": r[5],
            }
            for r in slices
        ],
    }
