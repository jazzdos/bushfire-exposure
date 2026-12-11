"""2026-12-10: what a live restore of the nightly dump leaves missing, and a route.

Scope: local only. Every dump and restore here runs in the test PostGIS
(container fire-exposure-testdb, PostgreSQL 17 with PostGIS 3.5) in uniquely
named scratch databases `t_restore_<uuid>`. Nothing ran on luminosity and
nothing touched the live database.

Question: the dump is `pg_dump -Fc -n meta -n core -n mart -U postgres exposure`
(deploy/backup/backup.sh), so the `ref` schema and the dagster database are
outside it. After `pg_restore --no-owner --no-privileges` into an empty
database (deploy/backup/restore-test.sh), then a ref reload, then
`fire-exposure migrate`, what is missing and does migrate recreate it?

Answer, scenario A (restore into an empty database with only postgis):

- pg_restore exits 1 with 6 error blocks and "errors ignored on restore: 6".
  Each view's error is `relation "ref.building_version" does not exist` and the
  three foreign keys' errors are `schema "ref" does not exist`. Every block
  mentions ref, so restore-test.sh tolerates them. The 6 failed objects are the
  views mart.exposure_current, mart.exposure_first_reported and
  mart.exposure_latest and the three foreign keys listed below. Before
  migration 7301 only mart.exposure_current read ref, so the count was 4; 7301
  made the two history views read ref.building_version.
- Missing after pg_restore, and does `fire-exposure migrate` recreate it. The
  answer is no for every line, because meta.schema_migrations is in the dump
  and lists all 14 migrations as applied, so migrate prints "no migrations to
  apply":
  - ref schema: ref
  - ref tables: ref.abs_edition, ref.building (partitioned), ref.building_v1
    (the partition of the fixture's building version 1), ref.building_version,
    ref.geometry_repair, ref.mesh_block, ref.postal_area,
    ref.static_heat_source. Their indexes, primary keys, unique and check
    constraints go with them, and so does the sequence
    ref.building_version_version_id_seq.
  - views: ref.building_current, mart.exposure_current,
    mart.exposure_first_reported and mart.exposure_latest. Only the three mart
    views are pg_restore errors; ref.building_current is
    missing because the schema is, with no error.
  - foreign keys: mart.exposure_computed.exposure_computed_building_version_id_fkey,
    mart.exposure_history.exposure_history_building_version_id_fkey,
    mart.exposure_history_version.exposure_history_version_building_version_id_fkey.
    The two ref-internal foreign keys ref.building.building_version_id_fkey and
    ref.building_v1.building_version_id_fkey are missing with the schema.
- `fire-exposure ref load-abs` fails in the restored database with exit 1 and
  an uncaught UndefinedTable for ref.abs_edition. `ref load-osm` fails with
  exit 1 and `relation "ref.building_version" does not exist`. migrate then
  applies nothing and the missing set is unchanged.
- SRID 9473: the dump holds no public schema, so spatial_ref_sys in the
  restored database has no 9473 row. The restored data is intact (core.hotspot
  geometries keep SRID 9473), but ST_Transform to 9473 fails with "Cannot find
  SRID (9473) in spatial_ref_sys". Migrate does not run 0001 again, so nothing
  registers it in scenario A.

Answer, scenario B (route that needs no code change). In an empty database with
postgis, run

    fire-exposure migrate
    fire-exposure ref load-abs
    fire-exposure ref load-osm
    pg_restore --clean --if-exists --no-owner --no-privileges \\
        -U postgres -d <db> < <day>.dump

(pg_restore runs inside the container as in deploy/backup/lib.sh, with the
dump on stdin). Observed: exit 0, empty stderr, the object inventory of ref,
meta, core and mart equals the source's (including mart.exposure_current,
ref.building_current and the three mart foreign keys), every meta, core and
mart table has the source's row count, and SRID 9473 is registered by migrate.
--clean --if-exists drops and recreates only the objects in the dump (meta,
core and mart), so the reloaded ref stays. In these tests the ref reload uses
`ref load-abs` and the helpers in tests/exposure_helpers.py for the building
version and buildings. Variants tried, each with its own test:

- B1 ref reloaded with the same building version id: the route above, works.
- B2 ref schema present but no building version loaded: pg_restore exits 1
  with 3 errors, the foreign keys are violated (`Key (building_version_id)=(1)
  is not present in table "building_version"`), and those 3 foreign keys are
  missing. restore-test.sh would tolerate all 3, because each block's command
  line mentions ref.building_version.
- B3 ref reloaded with building version id 2 instead of 1: the same 3 errors
  and 3 missing foreign keys. ref.building_version.version_id is a serial, so a
  reload of ref assigns ids in load order, and they must equal the ids that
  mart.exposure_computed and mart.exposure_history refer to.

Surprises: (1) the tolerated ref errors hide B2 and B3 from restore-test.sh, so
only the object inventory (the missing foreign keys) shows a bad route; row
counts are equal in both. (2) A database restored without the migrate step has
no SRID 9473. (3) ref.building_current is missing without any pg_restore error.

2026-12-11 (st-88bf): restore-test.sh now compares an inventory of constraints,
views and sequences in meta, core and mart (deploy/backup/inventory.sql) between
the source database and the restored scratch database. An object that depends
on ref is tolerated as absent only when the scratch database has no ref schema,
which is the ordinary nightly case. With a ref schema present, B2 (no building
version) and B3 (shifted version id) lose the three mart foreign keys and now
fail the check, as does a restore that loses the view mart.exposure_current.

2026-12-11 (st-e9eb): B4, a route for a source whose building version id is not
1. `shifted_source` is a source database whose building version id is 2 (the
B3 shift applied before the seed). On a scratch database that has been migrated
and had `ref load-abs`, `fire-exposure ref load-osm --pbf <file> --version-id 2
--extract-date 2026-11-01` registers the unregistered file under id 2 and loads
ref.building_v2. A following `pg_restore --clean --if-exists` then exits 0 with
empty stderr, keeps all three mart foreign keys, and the non-ref inventory and
the row counts equal the source's. The ref part of the inventory is not
compared: the test helpers name the geometry index building_v2_geom_gist and
the loader names it building_v2_geom_idx. The negative case loads the same
file as version 1 (`--version-id 1`) and the restore of the id-2 source then
returns 3 errors and loses the 3 foreign keys, so the id given to load-osm must
equal the id in the mart. Part B step 5 of the restore-local runbook uses
`--version-id`.

The tests skip when docker or the fire-exposure-testdb container is not
available (CI uses a service container under another name) or when
FIRE_EXPOSURE_TEST_DSN points at another server.
"""

import os
import re
import shutil
import subprocess
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Final, NamedTuple

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from typer.testing import CliRunner

import exposure_helpers as eh
from conftest import DEFAULT_DSN, admin_dsn, fresh_database
from fire_exposure.cli import build_app
from fire_exposure.db import DEFAULT_MIGRATIONS_DIR, discover_migrations
from fire_exposure.exposure import compute_exposure
from test_cli_ref_load_abs import fixture_options
from test_cli_ref_load_osm import filtered_pbf

pytestmark = pytest.mark.db

CONTAINER: Final = "fire-exposure-testdb"
BACKUP_DIR: Final = Path(__file__).resolve().parents[1] / "deploy" / "backup"
ROW_COUNTS_SQL: Final = BACKUP_DIR / "row-counts.sql"
INVENTORY_FILE: Final = BACKUP_DIR / "inventory.sql"
SCRIPT_FILES: Final = ("restore-test.sh", "row-counts.sql", "inventory.sql")
SCHEMAS: Final = ("ref", "meta", "core", "mart")
MIGRATION_COUNT: Final = 14

EXPECTED_REF_RELATIONS: Final = frozenset(
    {
        "table ref.abs_edition",
        "partitioned table ref.building",
        "table ref.building_v1",
        "table ref.building_version",
        "table ref.geometry_repair",
        "table ref.mesh_block",
        "table ref.postal_area",
        "table ref.static_heat_source",
        "sequence ref.building_version_version_id_seq",
        "view ref.building_current",
    }
)
MART_VIEW_FAILED: Final = "view mart.exposure_current"
MART_VIEWS_FAILED: Final = frozenset(
    {
        MART_VIEW_FAILED,
        "view mart.exposure_first_reported",
        "view mart.exposure_latest",
    }
)
MART_FOREIGN_KEYS: Final = frozenset(
    {
        "constraint foreign key mart.exposure_computed."
        "exposure_computed_building_version_id_fkey",
        "constraint foreign key mart.exposure_history."
        "exposure_history_building_version_id_fkey",
        "constraint foreign key mart.exposure_history_version."
        "exposure_history_version_building_version_id_fkey",
    }
)
MART_OBJECTS_MISSING: Final = MART_FOREIGN_KEYS | MART_VIEWS_FAILED
# Tables the source must hold rows in, so a restore that drops data is caught.
SEEDED_TABLES: Final = (
    "ref.abs_edition",
    "ref.mesh_block",
    "ref.postal_area",
    "ref.building_version",
    "ref.building",
    "meta.run",
    "meta.schema_migrations",
    "meta.fetch_log",
    "core.hotspot",
    "core.hotspot_slice",
    "mart.exposure_computed",
    "mart.exposure_daily",
    "mart.exposure_history_version",
    "mart.exposure_history",
)
SOURCE_ROW_COUNTS: Final = {
    "core.hotspot": 3,
    "mart.exposure_computed": 1,
    "mart.exposure_daily": 8,
    "mart.exposure_history": 8,
    "mart.exposure_history_version": 1,
    "meta.schema_migrations": MIGRATION_COUNT,
}
OBJECT_KINDS: Final = (
    "schema",
    "table",
    "partitioned table",
    "view",
    "sequence",
    "index",
    "partitioned index",
    "constraint foreign key",
    "constraint primary key",
    "constraint check",
    "constraint unique",
    "trigger",
    "function",
)
DUMP_COMMAND: Final = ("pg_dump", "-Fc", "-n", "meta", "-n", "core", "-n", "mart")

INVENTORY_SQL: Final = """
SELECT 'schema ' || nspname FROM pg_namespace WHERE nspname = ANY(%(schemas)s)
UNION ALL
SELECT CASE c.relkind
         WHEN 'r' THEN 'table' WHEN 'p' THEN 'partitioned table'
         WHEN 'v' THEN 'view' WHEN 'm' THEN 'materialized view'
         WHEN 'S' THEN 'sequence' WHEN 'i' THEN 'index'
         WHEN 'I' THEN 'partitioned index' WHEN 'f' THEN 'foreign table'
         ELSE 'relkind ' || c.relkind::text END
       || ' ' || n.nspname || '.' || c.relname
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = ANY(%(schemas)s)
UNION ALL
SELECT 'constraint ' || CASE k.contype
         WHEN 'p' THEN 'primary key' WHEN 'f' THEN 'foreign key'
         WHEN 'u' THEN 'unique' WHEN 'c' THEN 'check'
         WHEN 'x' THEN 'exclusion' WHEN 'n' THEN 'not null'
         ELSE k.contype::text END
       || ' ' || n.nspname || '.' || c.relname || '.' || k.conname
FROM pg_constraint k JOIN pg_class c ON c.oid = k.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = ANY(%(schemas)s)
UNION ALL
SELECT 'trigger ' || n.nspname || '.' || c.relname || '.' || t.tgname
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE NOT t.tgisinternal AND n.nspname = ANY(%(schemas)s)
UNION ALL
SELECT 'function ' || n.nspname || '.' || p.proname
       || '(' || pg_get_function_identity_arguments(p.oid) || ')'
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace
WHERE n.nspname = ANY(%(schemas)s)
"""
# The classification in deploy/backup/restore-test.sh: a block mentions ref when
# "ref" stands as a whole word.
MENTIONS_REF: Final = re.compile(r"(^|[^A-Za-z0-9_])ref([^A-Za-z0-9_]|$)")
ERROR_LINE: Final = re.compile(r"[Ee]rror")


class ErrorBlock(NamedTuple):
    mentions_ref: bool
    text: str


@dataclass(frozen=True, slots=True)
class Source:
    """The seeded source database's dump and what it held when dumped."""

    dump: Path
    database: str
    inventory: frozenset[str]
    counts: dict[str, int]
    version_id: int


@dataclass(frozen=True, slots=True)
class RestoreResult:
    returncode: int
    stderr: str
    errors: list[ErrorBlock]


def require_container() -> None:
    if shutil.which("docker") is None:
        pytest.skip("docker is not installed; the restore tools run in the container")
    if os.environ.get("FIRE_EXPOSURE_TEST_DSN", DEFAULT_DSN) != DEFAULT_DSN:
        pytest.skip("FIRE_EXPOSURE_TEST_DSN is not the local test container")
    listed = subprocess.run(
        ["docker", "ps", "-q", "--filter", f"name=^{CONTAINER}$"],
        capture_output=True,
        text=True,
        check=False,
    )
    if listed.returncode != 0 or not listed.stdout.strip():
        pytest.skip(f"container {CONTAINER} is not running")


def run_in_container(
    arguments: Sequence[str],
    *,
    stdin: Path | None = None,
    stdout: Path | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """Run a PostgreSQL tool in the test container, as lib.sh `pg` does."""
    command = ["docker", "exec", "-i", CONTAINER, *arguments]
    with open(stdin or os.devnull, "rb") as source_file:
        if stdout is None:
            return subprocess.run(
                command,
                stdin=source_file,
                capture_output=True,
                check=False,
            )
        with open(stdout, "wb") as sink:
            return subprocess.run(
                command,
                stdin=source_file,
                stdout=sink,
                stderr=subprocess.PIPE,
                check=False,
            )


def dsn_for(database: str) -> str:
    return make_conninfo(admin_dsn(), dbname=database)


@contextmanager
def scratch_database() -> Iterator[str]:
    """Create an empty database with only postgis; yield its name; always drop it."""
    name = f"t_restore_{uuid.uuid4().hex}"
    admin = psycopg.connect(admin_dsn(), autocommit=True)
    try:
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        with psycopg.connect(dsn_for(name), autocommit=True) as conn:
            conn.execute("CREATE EXTENSION postgis")
        yield name
    finally:
        try:
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(
                    sql.Identifier(name)
                )
            )
        finally:
            admin.close()


def object_inventory(dsn: str) -> frozenset[str]:
    """Describe every object in ref, meta, core and mart as one string each."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(INVENTORY_SQL, {"schemas": list(SCHEMAS)}).fetchall()
    return frozenset(row[0] for row in rows)


def row_counts(dsn: str) -> dict[str, int]:
    """Exact count per base table in meta, core and mart (row-counts.sql)."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(ROW_COUNTS_SQL.read_text()).fetchall()
    counts: dict[str, int] = {}
    for (line,) in rows:
        table, number = line.split(" ")
        counts[table] = int(number)
    return counts


def table_count(dsn: str, table: str) -> int:
    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute(f"SELECT count(*) FROM {table}").fetchone()  # noqa: S608  # table names are constants in this module
    assert row is not None
    return int(row[0])


def error_blocks(stderr: str) -> list[ErrorBlock]:
    """Split pg_restore stderr into error blocks as restore-test.sh does."""
    blocks: list[ErrorBlock] = []
    current = ""
    for line in [*stderr.splitlines(), "pg_restore: end"]:
        if line.startswith("pg_restore: "):
            if current:
                blocks.append(
                    ErrorBlock(MENTIONS_REF.search(current) is not None, current)
                )
            current = ""
            if "errors ignored on restore" in line:
                continue
            if "Error while PROCESSING TOC" in line:
                continue
            if ERROR_LINE.search(line):
                current = line
        elif current:
            current = f"{current} | {line}"
    return blocks


def restore(dump: Path, database: str, *options: str) -> RestoreResult:
    """Run pg_restore as restore-test.sh does, plus `options`, dump on stdin."""
    done = run_in_container(
        [
            "pg_restore",
            *options,
            "--no-owner",
            "--no-privileges",
            "-U",
            "postgres",
            "-d",
            database,
        ],
        stdin=dump,
    )
    stderr = done.stderr.decode()
    return RestoreResult(done.returncode, stderr, error_blocks(stderr))


def script_copy(tmp_path: Path) -> Path:
    """Copy restore-test.sh and its SQL beside a lib.sh that runs pg in Docker."""
    target = tmp_path / "scripts"
    target.mkdir()
    for name in SCRIPT_FILES:
        shutil.copy(BACKUP_DIR / name, target / name)
    (target / "lib.sh").write_text("pg() { docker exec -i " + CONTAINER + ' "$@"; }\n')
    script = target / "restore-test.sh"
    script.chmod(0o755)
    return script


def scratch_exists(name: str) -> bool:
    with psycopg.connect(admin_dsn(), autocommit=True) as conn:
        row = conn.execute(
            "SELECT count(*) FROM pg_database WHERE datname = %s", (name,)
        ).fetchone()
    assert row is not None
    return int(row[0]) > 0


def run_restore_test(
    script: Path, source: Source, tmp_path: Path, dump: Path, *extra: str
) -> tuple[subprocess.CompletedProcess[str], str]:
    """Run the copied restore-test.sh on `dump`; return the result and scratch name."""
    scratch = f"t_restore_{uuid.uuid4().hex}"
    env = {
        **os.environ,
        "FIRE_EXPOSURE_RESTORE_SOURCE_DB": source.database,
        "FIRE_EXPOSURE_RESTORE_SCRATCH": scratch,
        "TMPDIR": str(tmp_path),
    }
    done = subprocess.run(
        ["bash", str(script), *extra, str(dump)],
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    assert not scratch_exists(scratch), done.stdout + done.stderr
    return done, scratch


def last_line(output: str) -> str:
    return [line for line in output.splitlines() if line.strip()][-1]


def ref_schema_dump(source: Source, tmp_path: Path) -> Path:
    """A plain-SQL, schema-only dump of ref from the source, to prepare a scratch."""
    target = tmp_path / "ref-schema.sql"
    dumped = run_in_container(
        [
            "pg_dump",
            "-s",
            "-n",
            "ref",
            "--no-owner",
            "--no-privileges",
            "-U",
            "postgres",
            source.database,
        ],
        stdout=target,
    )
    assert dumped.returncode == 0, dumped.stderr.decode()
    return target


def invoke(*arguments: str) -> Any:
    return CliRunner().invoke(build_app(), list(arguments))


def seed_ref(conn: psycopg.Connection[Any], dsn: str) -> int:
    """Load the ABS fixtures, mesh blocks and one building version; return its id."""
    loaded = invoke("ref", "load-abs", "--dsn", dsn, *fixture_options())
    assert loaded.exit_code == 0, loaded.output
    eh.add_standard_mesh_blocks(conn)
    version_id = eh.add_building_version(conn, date(2026, 11, 1))
    x0, y0 = eh.X0, eh.Y0
    eh.add_building(conn, version_id, 1, eh.point(x0 + 500, y0), eh.MB_6001)
    eh.add_building(conn, version_id, 2, eh.square(x0 + 3000, y0, 10), eh.MB_6001)
    eh.add_building(conn, version_id, 3, eh.point(x0 + 12000, y0), eh.MB_6001)
    eh.add_building(conn, version_id, 4, eh.point(x0 + 20000, y0 + 700), eh.MB_6002)
    eh.add_building(conn, version_id, 5, eh.point(x0 + 20000, y0 + 50000), eh.MB_6002)
    eh.add_building(conn, version_id, 6, eh.point(x0, y0 + 26000), eh.MB_6003)
    eh.mark_loaded(conn, version_id)
    return version_id


def seed_dumped_schemas(conn: psycopg.Connection[Any]) -> None:
    """Hotspots, a run, a fetch log row, then the computed mart and history."""
    eh.add_hotspot(conn, "H1", eh.X0, eh.Y0)
    eh.add_hotspot(conn, "H2", eh.X0 + 20000, eh.Y0)
    eh.add_hotspot(conn, "H3", eh.X0, eh.Y0 + 30000)
    conn.execute(
        "INSERT INTO meta.fetch_log (dataset, as_of, url_redacted, path, sha256, "
        "bytes) VALUES ('firms_nrt', '20261115T000000Z', 'https://example.org/f', "
        "'raw/f.csv', %s, 10)",
        ("a" * 64,),
    )
    compute_exposure(conn, eh.start_run(conn), eh.DAY)


def build_source(
    tmp_path_factory: pytest.TempPathFactory, *, shift_version_id: bool
) -> Iterator[Source]:
    """Seed a source database and dump it exactly as backup.sh does.

    With `shift_version_id` a first building version is added and removed before
    the seed, so the fixture's building version gets id 2, as in case B3.
    """
    require_container()
    dump = tmp_path_factory.mktemp("restore_live") / "source.dump"
    with fresh_database(admin_dsn()) as dsn:
        conn = eh.migrated(dsn)
        try:
            if shift_version_id:
                eh.add_building_version(conn, date(2026, 10, 1))
                conn.execute("DELETE FROM ref.building_version")
            version_id = seed_ref(conn, dsn)
            seed_dumped_schemas(conn)
        finally:
            conn.close()
        database = conninfo_to_dict(dsn)["dbname"]
        assert database is not None
        dumped = run_in_container(
            [*DUMP_COMMAND, "-U", "postgres", database], stdout=dump
        )
        assert dumped.returncode == 0, dumped.stderr.decode()
        assert dump.stat().st_size > 0
        for table in SEEDED_TABLES:
            assert table_count(dsn, table) > 0, table
        yield Source(dump, database, object_inventory(dsn), row_counts(dsn), version_id)


@pytest.fixture(scope="module")
def source(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Source]:
    """A source database whose building version id is 1."""
    yield from build_source(tmp_path_factory, shift_version_id=False)


@pytest.fixture(scope="module")
def shifted_source(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Source]:
    """A source database whose building version id is 2."""
    yield from build_source(tmp_path_factory, shift_version_id=True)


def migrated_scratch(database: str) -> str:
    """Run `fire-exposure migrate` on the scratch database; return its DSN."""
    dsn = dsn_for(database)
    migrated = invoke("migrate", "--dsn", dsn)
    assert migrated.exit_code == 0, migrated.output
    assert migrated.output.splitlines()[-1].startswith("applied 7301 ")
    return dsn


def test_source_inventory_covers_every_object_kind_and_the_seeded_rows(
    source: Source,
) -> None:
    kinds = {item.rsplit(" ", 1)[0] for item in source.inventory}
    assert set(OBJECT_KINDS) <= kinds
    assert source.version_id == 1
    assert EXPECTED_REF_RELATIONS <= source.inventory
    assert MART_VIEWS_FAILED <= source.inventory
    assert MART_FOREIGN_KEYS <= source.inventory
    for table, expected in SOURCE_ROW_COUNTS.items():
        assert source.counts[table] == expected, table


def test_restore_into_empty_database_reports_six_ref_errors(source: Source) -> None:
    with scratch_database() as database:
        result = restore(source.dump, database)

        assert result.returncode == 1
        assert "errors ignored on restore: 6" in result.stderr
        assert len(result.errors) == 6
        assert all(block.mentions_ref for block in result.errors)
        view_errors = [b for b in result.errors if "CREATE VIEW" in b.text]
        foreign_key_errors = [b for b in result.errors if "CREATE VIEW" not in b.text]
        assert len(view_errors) == 3
        for view in MART_VIEWS_FAILED:
            name = view.removeprefix("view ")
            assert any(f"CREATE VIEW {name} " in block.text for block in view_errors)
        assert all(
            'relation "ref.building_version" does not exist' in block.text
            for block in view_errors
        )
        assert len(foreign_key_errors) == 3
        assert all(
            'schema "ref" does not exist' in block.text for block in foreign_key_errors
        )
        failed = " ".join(block.text for block in foreign_key_errors)
        for constraint in MART_FOREIGN_KEYS:
            assert constraint.rsplit(".", 1)[1] in failed


def test_restore_into_empty_database_misses_the_ref_schema_and_six_mart_objects(
    source: Source,
) -> None:
    with scratch_database() as database:
        dsn = dsn_for(database)
        restore(source.dump, database)
        restored = object_inventory(dsn)

        missing = source.inventory - restored
        assert restored - source.inventory == set()
        ref_missing = {
            item for item in missing if item == "schema ref" or " ref." in item
        }
        assert missing - ref_missing == MART_OBJECTS_MISSING
        assert ref_missing == {
            item for item in source.inventory if item == "schema ref" or " ref." in item
        }
        assert EXPECTED_REF_RELATIONS <= ref_missing
        assert "schema ref" in ref_missing
        assert not any(" ref." in item for item in restored)
        assert row_counts(dsn) == source.counts


def test_restore_into_empty_database_lacks_srid_9473(source: Source) -> None:
    with scratch_database() as database:
        dsn = dsn_for(database)
        restore(source.dump, database)
        with psycopg.connect(dsn, autocommit=True) as conn:
            registered = conn.execute(
                "SELECT count(*) FROM spatial_ref_sys WHERE srid = 9473"
            ).fetchone()
            hotspot_srids = conn.execute(
                "SELECT min(ST_SRID(geom)), max(ST_SRID(geom)) FROM core.hotspot"
            ).fetchone()
            assert registered == (0,)
            assert hotspot_srids == (9473, 9473)
            with pytest.raises(psycopg.errors.InternalError_) as raised:
                conn.execute(
                    "SELECT ST_Transform(ST_SetSRID(ST_MakePoint(115.86, -31.95), "
                    "4326), 9473)"
                )
            assert "Cannot find SRID (9473) in spatial_ref_sys" in str(raised.value)


def test_ref_load_commands_fail_in_the_restored_database(
    source: Source, tmp_path: Path
) -> None:
    with scratch_database() as database:
        dsn = dsn_for(database)
        restore(source.dump, database)

        loaded = invoke("ref", "load-abs", "--dsn", dsn, *fixture_options())
        assert loaded.exit_code == 1
        assert isinstance(loaded.exception, psycopg.errors.UndefinedTable)
        assert "ref.abs_edition" in str(loaded.exception)

        pbf = filtered_pbf(tmp_path)
        osm = invoke("ref", "load-osm", "--dsn", dsn, "--pbf", str(pbf))
        assert osm.exit_code == 1
        assert 'relation "ref.building_version" does not exist' in osm.output


def test_migrate_after_restore_applies_nothing_and_recreates_nothing(
    source: Source,
) -> None:
    with scratch_database() as database:
        dsn = dsn_for(database)
        restore(source.dump, database)
        restored = object_inventory(dsn)

        migrated = invoke("migrate", "--dsn", dsn)

        assert migrated.exit_code == 0, migrated.output
        assert migrated.output.splitlines() == ["no migrations to apply"]
        assert object_inventory(dsn) == restored
        assert source.inventory - restored != set()
        with psycopg.connect(dsn, autocommit=True) as conn:
            versions = [
                row[0]
                for row in conn.execute(
                    "SELECT version FROM meta.schema_migrations ORDER BY version"
                )
            ]
        assert versions == [
            version for version, _, _ in discover_migrations(DEFAULT_MIGRATIONS_DIR)
        ]
        assert len(versions) == MIGRATION_COUNT


def test_restore_clean_after_migrate_and_ref_reload_matches_the_source(
    source: Source,
) -> None:
    with scratch_database() as database:
        dsn = migrated_scratch(database)
        conn = eh.connect(dsn)
        try:
            version_id = seed_ref(conn, dsn)
        finally:
            conn.close()
        assert version_id == source.version_id
        before = object_inventory(dsn)

        result = restore(source.dump, database, "--clean", "--if-exists")

        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        assert result.errors == []
        restored = object_inventory(dsn)
        assert restored == source.inventory
        assert restored == before
        assert row_counts(dsn) == source.counts
        for table in ("ref.building_version", "ref.building", "ref.mesh_block"):
            assert table_count(dsn, table) > 0
        assert (
            table_count(dsn, "mart.exposure_current")
            == SOURCE_ROW_COUNTS["mart.exposure_daily"]
        )
        with psycopg.connect(dsn, autocommit=True) as conn:
            registered = conn.execute(
                "SELECT count(*) FROM spatial_ref_sys WHERE srid = 9473"
            ).fetchone()
        assert registered == (1,)


def test_restore_clean_with_ref_present_but_no_building_version_loses_foreign_keys(
    source: Source,
) -> None:
    with scratch_database() as database:
        dsn = migrated_scratch(database)

        result = restore(source.dump, database, "--clean", "--if-exists")

        assert result.returncode == 1
        assert "errors ignored on restore: 3" in result.stderr
        assert len(result.errors) == 3
        # restore-test.sh would tolerate all three: each block names ref.
        assert all(block.mentions_ref for block in result.errors)
        assert all(
            "violates foreign key constraint" in block.text for block in result.errors
        )
        missing = source.inventory - object_inventory(dsn)
        assert MART_FOREIGN_KEYS <= missing
        assert {item for item in missing if " ref." not in item} == MART_FOREIGN_KEYS
        assert row_counts(dsn) == source.counts


def test_restore_clean_with_a_shifted_building_version_id_loses_foreign_keys(
    source: Source,
) -> None:
    with scratch_database() as database:
        dsn = migrated_scratch(database)
        conn = eh.connect(dsn)
        try:
            # A first version, later removed, moves the serial on: the reload
            # registers the fixture version as 2, not as the 1 that mart holds.
            eh.add_building_version(conn, date(2026, 10, 1))
            conn.execute("DELETE FROM ref.building_version")
            version_id = seed_ref(conn, dsn)
        finally:
            conn.close()
        assert version_id == source.version_id + 1

        result = restore(source.dump, database, "--clean", "--if-exists")

        assert result.returncode == 1
        assert len(result.errors) == 3
        assert all(block.mentions_ref for block in result.errors)
        assert all(
            "Key (building_version_id)=(1) is not present" in block.text
            for block in result.errors
        )
        missing = source.inventory - object_inventory(dsn)
        assert {item for item in missing if " ref." not in item} == MART_FOREIGN_KEYS
        assert row_counts(dsn) == source.counts


def non_ref(inventory: frozenset[str]) -> frozenset[str]:
    """The items that are neither the ref schema nor an object inside it."""
    return frozenset(
        item for item in inventory if item != "schema ref" and " ref." not in item
    )


def load_osm_fixture(dsn: str, tmp_path: Path, version_id: int) -> Any:
    """`ref load-osm` of the fixture PBF under an explicit building version id."""
    return invoke(
        "ref",
        "load-osm",
        "--dsn",
        dsn,
        "--pbf",
        str(filtered_pbf(tmp_path)),
        "--version-id",
        str(version_id),
        "--extract-date",
        "2026-11-01",
    )


def building_version_ids(dsn: str) -> list[int]:
    with psycopg.connect(dsn, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT version_id FROM ref.building_version ORDER BY version_id"
        ).fetchall()
    return [row[0] for row in rows]


def test_restore_route_with_explicit_version_id_keeps_foreign_keys_when_the_source_id_is_not_1(  # noqa: E501  # the case names its route
    shifted_source: Source, tmp_path: Path
) -> None:
    assert shifted_source.version_id == 2
    with scratch_database() as database:
        dsn = migrated_scratch(database)
        loaded_abs = invoke("ref", "load-abs", "--dsn", dsn, *fixture_options())
        assert loaded_abs.exit_code == 0, loaded_abs.output
        loaded = load_osm_fixture(dsn, tmp_path, shifted_source.version_id)
        assert loaded.exit_code == 0, loaded.output
        assert "registered building version 2" in loaded.output.splitlines()[0]
        assert building_version_ids(dsn) == [2]

        result = restore(shifted_source.dump, database, "--clean", "--if-exists")

        assert result.returncode == 0, result.stderr
        assert result.stderr == ""
        assert result.errors == []
        restored = object_inventory(dsn)
        assert MART_FOREIGN_KEYS <= restored
        # The ref objects differ in name (the test helpers name the geometry
        # index building_v2_geom_gist, the loader building_v2_geom_idx), and
        # restore --clean touches only meta, core and mart.
        assert non_ref(restored) == non_ref(shifted_source.inventory)
        assert row_counts(dsn) == shifted_source.counts
        assert building_version_ids(dsn) == [2]


def test_restore_route_without_explicit_version_id_registers_id_1_and_loses_foreign_keys(  # noqa: E501  # the case names its route
    shifted_source: Source, tmp_path: Path
) -> None:
    with scratch_database() as database:
        dsn = migrated_scratch(database)
        loaded_abs = invoke("ref", "load-abs", "--dsn", dsn, *fixture_options())
        assert loaded_abs.exit_code == 0, loaded_abs.output
        loaded = load_osm_fixture(dsn, tmp_path, 1)
        assert loaded.exit_code == 0, loaded.output
        assert "registered building version 1" in loaded.output.splitlines()[0]
        assert building_version_ids(dsn) == [1]

        result = restore(shifted_source.dump, database, "--clean", "--if-exists")

        assert result.returncode == 1
        assert "errors ignored on restore: 3" in result.stderr
        assert len(result.errors) == 3
        assert all(
            "Key (building_version_id)=(2) is not present" in block.text
            for block in result.errors
        )
        missing = shifted_source.inventory - object_inventory(dsn)
        assert MART_FOREIGN_KEYS <= missing
        assert {item for item in missing if " ref." not in item} == MART_FOREIGN_KEYS
        assert row_counts(dsn) == shifted_source.counts


def test_error_blocks_flag_only_blocks_that_mention_ref() -> None:
    stderr = (
        "pg_restore: error: could not execute query: ERROR:  boom\n"
        "Command was: CREATE TABLE core.x (a int);\n"
        "\n"
        "pg_restore: error: could not execute query: ERROR:  nope\n"
        "Command was: ALTER TABLE mart.t ADD FOREIGN KEY (a) REFERENCES ref.b(a);\n"
        "\n"
        "pg_restore: warning: errors ignored on restore: 2\n"
    )
    assert [block.mentions_ref for block in error_blocks(stderr)] == [False, True]
    assert error_blocks("") == []
    assert error_blocks("pg_restore: warning: errors ignored on restore: 0\n") == []


def mart_foreign_key_names() -> list[str]:
    """`mart.<table>.<constraint>` for each foreign key in MART_FOREIGN_KEYS."""
    return sorted(item.rsplit(" ", 1)[1] for item in MART_FOREIGN_KEYS)


def test_inventory_sql_flags_only_ref_dependent_objects(source: Source) -> None:
    done = subprocess.run(
        [
            "docker",
            "exec",
            "-i",
            CONTAINER,
            "psql",
            "-U",
            "postgres",
            "-d",
            source.database,
            "-At",
            "-F",
            " ",
            "-v",
            "ON_ERROR_STOP=1",
            "-f",
            "-",
        ],
        input=INVENTORY_FILE.read_text(),
        capture_output=True,
        text=True,
        check=False,
    )

    assert done.returncode == 0, done.stderr
    lines = done.stdout.splitlines()
    assert lines
    flagged = {line for line in lines if line.endswith(" ref")}
    assert flagged == {
        *(f"constraint {name} ref" for name in mart_foreign_key_names()),
        *(f"{view} ref" for view in sorted(MART_VIEWS_FAILED)),
    }
    assert all(line.endswith((" ref", " -")) for line in lines)
    assert not any(line.split(" ")[1].startswith("ref.") for line in lines)
    assert {line.split(" ")[0] for line in lines} <= {"constraint", "view", "sequence"}
    assert any(line.startswith("sequence ") for line in lines)


def test_restore_test_passes_the_ordinary_nightly_case(
    source: Source, tmp_path: Path
) -> None:
    script = script_copy(tmp_path)

    done, _ = run_restore_test(script, source, tmp_path, source.dump)

    assert done.returncode == 0, done.stdout + done.stderr
    assert "6 tolerated pg_restore errors mentioning ref" in done.stdout
    inventory_line = next(
        line for line in done.stdout.splitlines() if "restore-test: inventory" in line
    )
    assert "0 missing, 6 tolerated" in inventory_line
    assert last_line(done.stdout).startswith(
        "restore-test: PASS dump source.dump, basis live"
    )


def test_restore_test_fails_when_ref_is_present_but_building_version_is_empty(
    source: Source, tmp_path: Path
) -> None:
    script = script_copy(tmp_path)
    prep = ref_schema_dump(source, tmp_path)

    done, _ = run_restore_test(
        script, source, tmp_path, source.dump, "--prep-sql", str(prep)
    )

    assert done.returncode != 0, done.stdout + done.stderr
    assert "3 tolerated pg_restore errors mentioning ref" in done.stdout
    lines = done.stdout.splitlines()
    for name in mart_foreign_key_names():
        assert f"  missing constraint {name}" in lines
    assert not any(line.startswith("  missing view") for line in lines)
    assert not any(line.endswith(" DIFF") for line in lines)
    assert last_line(done.stdout).startswith("restore-test: FAIL")
    assert "3 objects missing" in last_line(done.stdout)


def test_restore_test_fails_when_a_restored_view_is_missing(
    source: Source, tmp_path: Path
) -> None:
    script = script_copy(tmp_path)
    prep = tmp_path / "ref-only.sql"
    prep.write_text("CREATE SCHEMA ref;\n")

    done, _ = run_restore_test(
        script, source, tmp_path, source.dump, "--prep-sql", str(prep)
    )

    assert done.returncode != 0, done.stdout + done.stderr
    lines = done.stdout.splitlines()
    for view in sorted(MART_VIEWS_FAILED):
        assert f"  missing {view}" in lines
    for name in mart_foreign_key_names():
        assert f"  missing constraint {name}" in lines
    assert last_line(done.stdout).startswith("restore-test: FAIL")
    assert "6 objects missing" in last_line(done.stdout)


def test_restore_test_rejects_a_missing_prep_sql_file(
    source: Source, tmp_path: Path
) -> None:
    script = script_copy(tmp_path)
    absent = tmp_path / "no-such-prep.sql"

    done, _ = run_restore_test(
        script, source, tmp_path, source.dump, "--prep-sql", str(absent)
    )

    assert done.returncode == 2
    assert f"restore-test: --prep-sql needs an existing file: {absent}" in done.stderr
