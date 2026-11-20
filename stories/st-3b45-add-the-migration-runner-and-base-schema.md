---
id: st-3b45
title: Add the migration runner and base schemas
type: feature
epic: st-6c8f
priority: P0
depends_on: [st-c012]
touches: [src/fire_exposure/db.py, src/fire_exposure/cli/__init__.py, src/fire_exposure/cli/migrate.py, src/fire_exposure/sql/migrations/0001_base.sql, src/fire_exposure/sql/__init__.py, tests/test_db_migrate.py, tests/test_cli_discovery.py, pyproject.toml, uv.lock, docs/walkthroughs/04-*]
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

## Implementation Notes

- 2026-11-20T07:22:18.605Z: Decision 2026-11-20 (Jarrod approved st-c012 option (a)): the stock PostGIS image has no EPSG:9473 row, so 0001_base.sql inserts it idempotently (INSERT INTO spatial_ref_sys ... ON CONFLICT (srid) DO NOTHING, auth_name 'EPSG', auth_srid 9473, srtext and proj4text from PROJ) before the DO block that raises if 9473 is missing, and asserts ST_Transform of a WA point to 9473 succeeds. Reuse the exact row st-c012 registers so the test fixture and the migration agree.
- 2026-11-20T07:37:47.511Z: Hand-off from st-c012: the db_dsn fixture in tests/conftest.py pre-registers SRID 9473 (INSERT ... ON CONFLICT (srid) DO NOTHING) in every test database. 0001_base.sql must copy the literals EPSG_9473_SRTEXT and EPSG_9473_PROJ4TEXT from tests/conftest.py into its own insert, because a SQL file cannot import them. The fixture's row would mask a migration that omits the insert, so the 0001 test must run on a database without it (for example a fixture option that skips registration) and assert the row exists after migrate.

## Questions
