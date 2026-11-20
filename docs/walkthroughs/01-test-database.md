# 01 Test database

## What changed

- `scripts/db-up` starts a disposable PostGIS container named `fire-exposure-testdb` and waits until it accepts TCP connections. It is idempotent: a running container is left alone, a stopped one is restarted, a missing one is created.
- The host runs the container under Colima (no Docker Desktop). Install and first start on the dev machine:

  ```
  brew install colima docker
  colima start --cpu 2 --memory 4 --disk 10 --vm-type vz --vz-rosetta
  ```

- Disk free on `/` (from `df -h /`): 25Gi before install, 24Gi after `colima start`, 22Gi after the image pull and first container start.
- The image is pinned by the linux/amd64 manifest digest, not the multi-arch index digest:
  `postgis/postgis:17-3.5@sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba`
- DSN: `postgresql://postgres@127.0.0.1:55432/postgres`
- Added `psycopg[binary]>=3.2,<4` as a runtime dependency.
- Added `tests/conftest.py` with the fixture `db_dsn`. For every test marked `db` it:
  - creates a database named `t_<uuid4 hex>` on the server at `FIRE_EXPOSURE_TEST_DSN` (default `postgresql://postgres@127.0.0.1:55432/postgres`);
  - runs `CREATE EXTENSION IF NOT EXISTS postgis` in it;
  - registers EPSG:9473 in `spatial_ref_sys`;
  - yields the DSN of the new database, then drops it with `DROP DATABASE ... WITH (FORCE)`.
- An autouse fixture in the same file applies `db_dsn` to every `db` test, so a test needs only the marker. When the server is unreachable the `db` tests fail, they are not skipped, with a message that names `scripts/db-up`.
- Added `tests/test_db_fixture.py`. Its tests check:
  - the PostGIS version is reported;
  - SRID 9473 is present, and `ST_Transform` from 4326 to 9473 of a point in Western Australia gives a finite result;
  - registering 9473 twice is harmless;
  - two tests can create a table with the same name, because each has its own database;
  - the database name matches `t_<32 hex>` and the database is gone after the context manager exits, both normally and when the test body raises (the fixture body lives in the context manager `fresh_database(admin_dsn)` in `conftest.py`, which `db_dsn` wraps);
  - a subprocess run with the DSN pointed at an unreachable port fails and the output names `scripts/db-up`.

## Why

- amd64 under Rosetta: the `postgis/postgis` image is published for linux/amd64 only. The Colima VM is arm64, so `--vz-rosetta` runs the amd64 binaries at near-native speed instead of slow QEMU emulation.
- PostgreSQL 17, not 18: PostgreSQL 18 images move the data directory, which breaks the `--tmpfs /var/lib/postgresql/data` mount.
- Trust auth, loopback port, tmpfs data: the port is published as `127.0.0.1:55432` only, so nothing off the machine can connect and a password adds nothing. Data on tmpfs means removing the container discards all state, so every run starts clean.
- Readiness uses `pg_isready -h 127.0.0.1` (TCP) because the image's init phase runs a temporary server that listens on the Unix socket only; a socket check would report ready too early.
- The digest pin keeps local and CI runs on the same image; the `IMAGE=` line in `scripts/db-up` is the single place it is set.
- The fixture inserts EPSG:9473 itself. The stock `postgis/postgis:17-3.5` image (PostGIS 3.5.2, PROJ 7.2.1) has EPSG:9473 (GDA2020 / Australian Albers) in PROJ's `proj.db` but no row in `spatial_ref_sys` (checked 2026-11-20). PostGIS 3.6.4 also lacks it, so bumping the image does not help. The design stores geometry in 9473, so after `CREATE EXTENSION` the fixture runs `INSERT ... ON CONFLICT (srid) DO NOTHING`, with `srtext` in WKT1_GDAL and `proj4text` both taken from PROJ. The alternative of storing in EPSG:3577 (GDA94) was rejected because of a datum shift of about 1.8 m. The row is a named constant in `tests/conftest.py`. The later `0001_base.sql` migration (S04) cannot import a Python constant, so it copies the same literals into its own `INSERT ... ON CONFLICT DO NOTHING`. Because the fixture pre-registers 9473 in every `db` test, S04's migration tests cannot detect a `0001_base.sql` that omits the insert; its 0001 test must run on a database without the fixture's row (for example a bare-database option), see the hand-off note in `stories/st-3b45-*.md`.
- One database per test, not a cloned template. `spatial_ref_sys` is per database, so each test database repeats the extension and the row. A template database was rejected because the template has to be built under a lock, and Postgres refuses to clone a template while other connections to it are open, which would race when several worktrees share one server. The cost is about a second or two per `db` test under emulation. Revisit with a template if the `db` suite grows large.
- `db` tests are not deselected by default. CI runs them against the same DSN shape, so the default `uv run pytest -q` needs the server up.

## How to check

Run `scripts/db-up` before `uv run pytest -q`.

```
scripts/db-up                  # exit 0; run twice, both exit 0
docker ps -q --filter name=fire-exposure-testdb | wc -l      # 1
docker port fire-exposure-testdb                              # 5432/tcp -> 127.0.0.1:55432
docker exec fire-exposure-testdb psql -U postgres -h 127.0.0.1 -Atc 'select postgis_full_version()'
```

Check the image is amd64:

```
docker image inspect --format '{{.Architecture}}' postgis/postgis:17-3.5@sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba
```

Expected: `amd64`.

Run the database tests:

```
uv run pytest -q -m db
```

Expected: all tests pass.

Check that a stopped server fails the tests rather than skipping them:

```
docker stop fire-exposure-testdb
uv run pytest -q -m db; echo rc=$?
scripts/db-up
```

Expected: the pytest run exits non-zero, shows failures and no skips, and the output names `scripts/db-up`. The last command brings the server back.

To reset: `docker rm -f fire-exposure-testdb && scripts/db-up`.

## Likely questions

- Why not a password? Loopback-only binding and throwaway tmpfs data; see Why.
- Why does the first run take about 25 seconds? Image pull on first use, then PostgreSQL init under Rosetta.
- Where does Colima's VM disk live? Under `~/.colima`, capped at 10 GiB by `--disk 10`.
- Is SRID 9473 present in `spatial_ref_sys`? Not in this image: `select count(*) from spatial_ref_sys where srid=9473` returns 0 on a fresh database (PostGIS 3.5.2 and 3.6.4 both lack it). The `db_dsn` fixture inserts the row into each test database, so tests see it; see Why.
- Why fail instead of skip when the server is down? A skipped `db` test hides a broken environment, and CI would go green with no database coverage.
- Does CI use the same setup? It reuses the DSN shape: a PostGIS service reachable at the same DSN with trust auth.
- Why a tmpfs? State vanishes when the container is removed. Restarting the container loses only the test databases, which each test drops anyway.
