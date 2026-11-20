---
id: st-3b45
title: Add the migration runner and base schemas
type: feature
epic: st-6c8f
priority: P0
depends_on: [st-c012]
touches: [docs/walkthroughs/04-migrations.md, pyproject.toml, src/fire_exposure/cli/__init__.py, src/fire_exposure/cli/migrate.py, src/fire_exposure/db.py, src/fire_exposure/sql/__init__.py, src/fire_exposure/sql/migrations/0001_base.sql, tests/test_cli_discovery.py, tests/test_db_migrate.py, uv.lock]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design sections 5 and 8. `src/fire_exposure/db.py`: `connect(dsn)` with psycopg 3, and `migrate(conn, migrations_dir=None)` that applies every unapplied `src/fire_exposure/sql/migrations/NNNN_slug.sql` in numeric order, each in its own transaction, including a file numbered below the newest applied one (story-numbered migrations can merge out of order), recording version, name, sha256 and applied time in `meta.schema_migrations` (the runner creates `meta` and that table itself before the first file). An applied file whose sha256 changed raises `MigrationChecksumError` and nothing is applied.

`0001_base.sql`: `CREATE EXTENSION IF NOT EXISTS postgis`, schemas `core`, `ref` and `mart`, and a `DO` block that raises if SRID 9473 is missing from `spatial_ref_sys` (design section 6, CRS). The SQL files are package data so the image (S23) carries them.

CLI: package `src/fire_exposure/cli/`. `cli/__init__.py` builds the Typer app, exposed as the console script `fire-exposure`, and imports every module in the package with `pkgutil`, calling each module's `register(app)`; it holds no commands itself. `cli/__init__.py` also provides `group(app, name)`, which returns one shared Typer sub-app per name, so `ref` commands from several modules share a `ref` group. `cli/migrate.py` registers `migrate`, taking `--dsn` or `FIRE_EXPOSURE_DSN`. Add `typer` with an upper bound.

## Acceptance Criteria

- [ ] On an empty database, `migrate` creates schemas meta, core, ref and mart and records version 0001 (db test).
- [ ] A second `migrate` applies nothing and leaves `meta.schema_migrations` unchanged (db test).
- [ ] Changing the bytes of an applied migration makes `migrate` raise `MigrationChecksumError` (db test with a temporary migrations directory).
- [ ] A migration that fails part-way leaves no partial objects and no `meta.schema_migrations` row (db test).
- [ ] `uv run fire-exposure migrate --help` exits 0.
- [ ] `tests/test_cli_discovery.py` adds a temporary module with a `register(app)` to the package path and finds its command in `fire-exposure --help`, with no edit to `cli/__init__.py`.
- [ ] With 0001 and 0301 applied, adding 0201 and running `migrate` applies 0201 and records it (db test with a temporary migrations directory).
- [ ] `uv build` produces a wheel whose file list includes `fire_exposure/sql/migrations/0001_base.sql`.
- [ ] `docs/walkthroughs/04-migrations.md` exists with the four walkthrough headings.

## Implementation Plan

# st-3b45 plan: migration runner, base schemas, pkgutil CLI

Verified in the worktree (main at 0bccf23): `src/fire_exposure/` holds `__init__.py`, `http.py`, `sources/`, `areas.toml`; `cli/` and `sql/` do not exist. `pyproject.toml` has `psycopg[binary]>=3.2,<4`, hatchling with `packages = ["src/fire_exposure"]` (so non-Python files under the package ship in the wheel), no `[project.scripts]`, no typer. `tests/conftest.py` has `EPSG_9473_SRTEXT`, `EPSG_9473_PROJ4TEXT`, `REGISTER_EPSG_9473_SQL`, `fresh_database`, `db_dsn`, and the autouse `_require_db` fixture (db tests fail, never skip, when the server is down). The walkthrough dir has 01, 02, 05 to 07, 09, 13a, 32, 34, so `04-migrations.md` is free. Nothing contradicts the story; no prerequisite is missing. `tests/conftest.py` is not edited.

Decisions fixed by this plan (so tasks do not diverge):
- `meta.schema_migrations` columns: `version integer primary key`, `name text not null` (the slug, e.g. `base`), `sha256 text not null` (hex of the file's raw bytes), `applied_at timestamptz not null default now()`. Version 0001 is stored as integer 1; files sort and apply by `int(version)`.
- `migrate(conn, migrations_dir=None) -> list[int]` returns the versions it applied, in order. Default directory is `Path(__file__).parent / "sql" / "migrations"`.
- Each file runs in its own real transaction (`with conn.transaction():`) together with its `schema_migrations` insert, so a failure leaves no objects and no row. All checksums are verified before anything is applied.
- `connect(dsn)` returns an autocommit psycopg 3 connection; `migrate` raises if handed a connection already inside a transaction.
- CLI: `build_app()` in `cli/__init__.py` walks `fire_exposure.cli.__path__` with pkgutil at call time. Typer collapses a single-command app into that command (so `fire-exposure migrate --help` would break); a no-op `@app.callback()` inside `build_app` prevents that and is not a command.

## Batch 1: runner, SQL, db tests

1. `src/fire_exposure/sql/__init__.py`: docstring only (makes `sql` a package; `migrations/` stays a plain data directory).
2. `src/fire_exposure/db.py`: `connect(dsn)`, `MigrationChecksumError(Exception)`, `migrate(conn, migrations_dir=None)`.
   - Filename pattern `^(\d{4})_([a-z0-9_]+)\.sql$`; any other `*.sql` in the directory raises `ValueError`; duplicate version numbers raise `ValueError`.
   - Bootstrap in one transaction: `CREATE SCHEMA IF NOT EXISTS meta` and `CREATE TABLE IF NOT EXISTS meta.schema_migrations (...)`.
   - Read applied rows; for each applied version whose file exists and whose sha256 differs, raise `MigrationChecksumError` before applying anything. Applied versions with no file are ignored.
   - Apply every file whose version is not applied, in numeric order, including versions below the newest applied one. Run the SQL text with `conn.execute(text)` (no params, so multi-statement files and `%` are safe) inside `conn.transaction()` and insert the row in the same transaction.
3. `src/fire_exposure/sql/migrations/0001_base.sql`: `CREATE EXTENSION IF NOT EXISTS postgis`; `CREATE SCHEMA IF NOT EXISTS` for meta, core, ref, mart; `INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text) VALUES (9473, 'EPSG', 9473, '<srtext>', '<proj4text>') ON CONFLICT (srid) DO NOTHING` with the two literals copied byte for byte from `tests/conftest.py` (they contain no single quotes); then a `DO` block that raises if SRID 9473 is missing and performs `ST_Transform(ST_SetSRID(ST_MakePoint(115.86, -31.95), 4326), 9473)` to assert the transform works. A header comment says the literals must match `tests/conftest.py`.
4. `tests/test_db_migrate.py` (all `@pytest.mark.db`, using `db_dsn`):
   - `test_empty_db_creates_schemas_and_records_0001`: delete SRID 9473 first on a separate connection (proves the migration registers it, since the fixture row would mask an omission), run `migrate` against the shipped directory, assert schemas meta, core, ref, mart exist, `meta.schema_migrations` has `(1, 'base', <sha256 of the shipped file>)`, the 9473 row exists with auth_name `EPSG`, its srtext and proj4text equal the conftest constants, and `ST_Transform` of 115.86 E, 31.95 S to 9473 returns finite values. Return value is `[1]`.
   - `test_second_migrate_applies_nothing`: rows (including `applied_at`) identical before and after; return value `[]`.
   - `test_changed_bytes_raise_checksum_error`: tmp dir with 0001 and 0002; migrate; rewrite 0001 bytes and add 0003; `migrate` raises `MigrationChecksumError`, 0003 is not applied and not recorded.
   - `test_failing_migration_leaves_nothing`: tmp dir with a good 0001 and a 0002 that does `CREATE TABLE public.partial_t (id int); SELECT 1/0;`; migrate raises `psycopg.errors.DivisionByZero`; `public.partial_t` does not exist, only version 1 is recorded.
   - `test_out_of_order_migration_is_applied`: tmp dir with 0001 and 0301 applied, then add 0201; migrate returns `[201]`, rows are 1, 201, 301, and 0201's effect is visible.
   - Unit-level (no db) tests for the filename guard: a stray `bad-name.sql` and a duplicate version raise `ValueError`.
   Temporary migrations use plain SQL (create schema or table) that does not need postgis.

## Batch 2: CLI, packaging, walkthrough

5. `pyproject.toml` and `uv.lock`: `uv add "typer>=0.12,<1"`; add `[project.scripts]` `fire-exposure = "fire_exposure.cli:main"`; run `uv sync` so the script is installed in `.venv`.
6. `src/fire_exposure/cli/__init__.py`: `build_app()`, `group(app, name)`, `main()`; no commands. `group` keeps a `WeakKeyDictionary[typer.Typer, dict[str, typer.Typer]]` so repeated calls for one app and name return one sub-app (created with `no_args_is_help=True` and attached with `app.add_typer(sub, name=name)`). `build_app` iterates `pkgutil.iter_modules(fire_exposure.cli.__path__, "fire_exposure.cli.")`, imports each, skips names starting with `_`, and calls `register(app)`; a module without `register` raises `TypeError` naming the module.
7. `src/fire_exposure/cli/migrate.py`: `register(app)` adds command `migrate` with `--dsn` (envvar `FIRE_EXPOSURE_DSN`, required). It calls `connect` and `migrate`, prints one line per applied version (or "no migrations to apply"), prints `MigrationChecksumError` to stderr and exits 1. It never prints the DSN.
8. `tests/test_cli_discovery.py`:
   - `test_new_module_is_discovered`: write a temp module with `register(app)` adding command `zz-temp-probe` into a tmp dir, monkeypatch `fire_exposure.cli.__path__` to append it, `importlib.invalidate_caches()`, run `CliRunner().invoke(build_app(), ["--help"])`; output lists the command; `sys.modules` entry removed afterward. `cli/__init__.py` is not edited.
   - `test_group_is_shared`: two temp modules each add a command to `group(app, "ref")`; `ref --help` lists both and `group` returns the same object twice.
   - `test_missing_register_raises`: temp module without `register` makes `build_app()` raise `TypeError`.
   - `test_migrate_help_exits_0` (CliRunner) and `test_console_script_migrate_help`: run `Path(sys.executable).parent / "fire-exposure" migrate --help` as a subprocess, exit 0.
   - db tests: `migrate --dsn <db_dsn>` exits 0 and creates the schemas; with `FIRE_EXPOSURE_DSN` set instead of `--dsn` it also works; a changed migration exits non-zero (via the module's directory override is not needed: use the real `migrate` function test for that, CLI covers the success paths).
9. `tests/test_db_migrate.py` (append): `test_wheel_contains_migration`: `uv build --wheel --out-dir <tmp_path>` from the repo root, open the wheel with `zipfile`, assert `fire_exposure/sql/migrations/0001_base.sql` is listed. Nothing is left in `dist/`.
10. `docs/walkthroughs/04-migrations.md`: exactly four H2 headings (`## What changed`, `## Why`, `## How to check`, `## Likely questions`), flat factual prose, no em dashes, in the style of `01-test-database.md`. Covers the runner semantics, schema_migrations columns, out-of-order rule, checksum rule, the 9473 insert and why the 0001 test deletes the fixture's row, pkgutil discovery and the Typer single-command collapse, packaging of the SQL.

Final gates in the worktree: `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `scripts/scan-identity`, `scripts/scan-history`; `git status` shows no `dist/` or stray build output. Implementers do not commit.

## Implementation Notes

- 2026-11-20T07:22:18.605Z: Decision 2026-11-20 (Jarrod approved st-c012 option (a)): the stock PostGIS image has no EPSG:9473 row, so 0001_base.sql inserts it idempotently (INSERT INTO spatial_ref_sys ... ON CONFLICT (srid) DO NOTHING, auth_name 'EPSG', auth_srid 9473, srtext and proj4text from PROJ) before the DO block that raises if 9473 is missing, and asserts ST_Transform of a WA point to 9473 succeeds. Reuse the exact row st-c012 registers so the test fixture and the migration agree.
- 2026-11-20T07:37:47.511Z: Hand-off from st-c012: the db_dsn fixture in tests/conftest.py pre-registers SRID 9473 (INSERT ... ON CONFLICT (srid) DO NOTHING) in every test database. 0001_base.sql must copy the literals EPSG_9473_SRTEXT and EPSG_9473_PROJ4TEXT from tests/conftest.py into its own insert, because a SQL file cannot import them. The fixture's row would mask a migration that omits the insert, so the 0001 test must run on a database without it (for example a fixture option that skips registration) and assert the row exists after migrate.
- 2026-11-20T09:17:26.403Z: Built 2026-11-20 with kit:build-flow in two sequential batches (the planner returned one batch of two dependent tasks; the orchestrator split it). Commit 93416e5 on story/st-3b45. Evidence: uv run pytest -q 240 passed, 1 live deselected; ruff check and format clean; mypy strict clean on 10 source files; uv run fire-exposure migrate --help exits 0; scan-identity and scan-history exit 0; the gitleaks hook passed on the commit. Every AC has a named passing test in tests/test_db_migrate.py or tests/test_cli_discovery.py, including test_wheel_contains_migration (uv build into tmp_path). typer 0.29.2 is locked and now depends on pydantic and rich, not click. Additions beyond the plan: discover_migrations (filename guard without a db), test_non_autocommit_connection_is_rejected, test_underscore_modules_are_skipped, test_failed_connection_does_not_print_dsn_password. The batch 2 implementer reported writing tests and code together rather than test first; the review gate passed both batches.

## Questions
