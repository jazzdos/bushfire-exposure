# 04 Migrations

## What changed

- `src/fire_exposure/db.py` adds `connect(dsn)`, `migrate(conn, migrations_dir=None)` and `MigrationChecksumError`. `connect` opens an autocommit connection. `migrate` returns the list of versions it applied.
- The runner reads `NNNN_slug.sql` files from `src/fire_exposure/sql/migrations/`. A file name that does not match, or two files with one version, raises `ValueError`.
- Applied versions are recorded in `meta.schema_migrations` with columns `version integer` (primary key), `name text`, `sha256 text` and `applied_at timestamptz`. File `0001_base.sql` is stored as the integer `1`.
- Each migration file runs in its own transaction together with its bookkeeping insert. A failure rolls back that file and leaves earlier files applied.
- Numbering is not required to be contiguous or increasing in time. Any file whose version is not yet recorded is applied, in ascending version order, so a file numbered 0201 that arrives after 0301 is still applied.
- Before anything is applied, the runner hashes every file that is already recorded and compares the sha256. A mismatch raises `MigrationChecksumError` and nothing new is applied.
- `0001_base.sql` does the following:
  - `CREATE EXTENSION IF NOT EXISTS postgis`;
  - creates the schemas `meta`, `core`, `ref` and `mart`;
  - inserts EPSG:9473 (GDA2020 / Australian Albers) into `spatial_ref_sys` with `ON CONFLICT (srid) DO NOTHING`. The literals are copied from `tests/conftest.py` because the stock PostGIS image has no row for 9473 and SQL cannot import a Python constant;
  - runs a `DO` block that raises if SRID 9473 is missing and checks that `ST_Transform` from 4326 to 9473 returns a value.
- The 0001 test deletes the fixture's 9473 row before migrating. The `db_dsn` fixture pre-registers 9473 in every database, so without the delete a migration that omitted the insert would still pass.
- `src/fire_exposure/cli/__init__.py` holds no commands. It has three functions:
  - `build_app()` walks `fire_exposure.cli.__path__` with `pkgutil.iter_modules` each time it is called, imports every module whose last name part does not start with an underscore, and calls its `register(app)`. A module without a callable `register` raises `TypeError` naming the module;
  - `group(app, name)` returns one shared sub-app per `(app, name)`, kept in a `WeakKeyDictionary`, so several modules can add commands to one `ref` group;
  - `main()` is the console script, `fire-exposure = "fire_exposure.cli:main"` in `[project.scripts]`.
- `src/fire_exposure/cli/migrate.py` registers `migrate` with a required `--dsn` option that also reads `FIRE_EXPOSURE_DSN`. It prints `applied 0001 base` per applied version, or `no migrations to apply`. On `MigrationChecksumError` it prints the message to stderr and exits 1. It never prints the DSN.
- `typer>=0.12,<1` is a new runtime dependency. The SQL files ship as package data inside the wheel because hatch packages the whole `src/fire_exposure` tree.
- `tests/test_cli_discovery.py` covers discovery of a module added at test time, skipped underscore modules, shared groups, the missing-`register` error, `--help` output, the installed console script and the `migrate` command against a database. `tests/test_db_migrate.py` gains a wheel-contents test.

## Why

- Discovery by `pkgutil` means parallel stories each add one file under `cli/` and never edit a shared registry, so there are no merge conflicts on the CLI.
- `group()` exists because two stories may both want `fire-exposure ref ...`. Creating the sub-app in each module would register two `ref` groups. A shared helper gives one.
- Typer collapses an app with a single command into that command, so `fire-exposure migrate --help` would fail with "unexpected extra argument". A no-op `@app.callback()` keeps the app a command group. This was checked by running a one-command app without a callback.
- `__path__` is read inside `build_app()`, not at import time, so a test can append a temporary directory and see a new module without editing the package.
- There is no module-level `app`. Command modules import from `fire_exposure.cli`, so discovery at import time would be circular.
- The checksum check runs before any apply so an edited, already-applied file is caught before the database changes further.
- `typer` is capped below 1 so a major release cannot change behaviour unannounced.

## How to check

Run `scripts/db-up` first, then:

```
uv run pytest -q tests/test_db_migrate.py tests/test_cli_discovery.py
```

Expected: all tests pass.

```
uv run fire-exposure migrate --help; echo rc=$?
```

Expected: usage text that shows `--dsn` and `FIRE_EXPOSURE_DSN`, then `rc=0`.

Run against a scratch database:

```
docker exec fire-exposure-testdb psql -U postgres -h 127.0.0.1 -c 'CREATE DATABASE scratch'
uv run fire-exposure migrate --dsn postgresql://postgres@127.0.0.1:55432/scratch
uv run fire-exposure migrate --dsn postgresql://postgres@127.0.0.1:55432/scratch
docker exec fire-exposure-testdb psql -U postgres -h 127.0.0.1 -c 'DROP DATABASE scratch'
```

Expected: the first run prints `applied 0001 base`, the second prints `no migrations to apply`, both exit 0.

Check the wheel carries the SQL:

```
uv build --wheel --out-dir "$(mktemp -d)"
unzip -l <that dir>/*.whl | grep migrations
```

Expected: a line for `fire_exposure/sql/migrations/0001_base.sql`.

## Likely questions

- Why not Alembic? The schema is SQL-first with PostGIS objects, and the project needs ordered files and a checksum, not model diffing or downgrades. About 80 lines of runner avoids a dependency and a second schema language.
- Why checksums? They catch an edit to a migration that is already applied, which would leave databases differing silently. The fix is a new migration file.
- Why is out-of-order numbering allowed? Stories are built in parallel and merge in any order. Requiring a version above the highest applied one would force renumbering at merge time.
- What happens on a failed migration? Its transaction rolls back, so none of its statements persist and no row is recorded. Earlier files stay applied and the exception propagates. Fix the file and run again.
- Why a shared group helper? See Why: it keeps `ref` a single group across modules.
- Why does the 0001 test delete the 9473 row first? See What changed: the fixture registers it, which would hide a missing insert.
