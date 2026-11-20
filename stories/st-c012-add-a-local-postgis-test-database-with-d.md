---
id: st-c012
title: Add a local PostGIS test database with db-up
type: chore
epic: st-6c8f
priority: P0
depends_on: []
touches: [docs/walkthroughs/01-test-database.md, pyproject.toml, scripts/db-up, tests/conftest.py, tests/test_db_fixture.py, uv.lock]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
parked_complexity: routine
---
## Description

lux has no container runtime. Design section 8 ("Test database on lux") chose Colima from Homebrew. This story installs it and gives every later story a disposable PostGIS for `db`-marked tests.

- Install with `brew install colima docker` and start with explicit caps and Rosetta: `colima start --cpu 2 --memory 4 --disk 10 --vm-type vz --vz-rosetta`. The official `postgis/postgis:17-3.5` image is published for linux/amd64 only (Docker Hub, 2026-11-20) and lux is arm64. lux had 14 GiB free on the system disk on 2026-11-20, so the disk cap is 10 GiB; record free space before and after in the walkthrough.
- `scripts/db-up` (bash, `set -euo pipefail`): starts Colima if stopped, then starts or reuses a container named `fire-exposure-testdb` from `postgis/postgis:17-3.5` pinned by its linux/amd64 manifest digest and run with `--platform linux/amd64` (the same digest then serves CI and luminosity, both amd64; PostgreSQL 18 images move the data directory, so stay on 17), published on `127.0.0.1:55432` only, `POSTGRES_HOST_AUTH_METHOD=trust`, data on tmpfs. Waits until `pg_isready` passes. Safe to run repeatedly.
- `tests/conftest.py`: DSN from `FIRE_EXPOSURE_TEST_DSN`, default `postgresql://postgres@127.0.0.1:55432/postgres`. A fixture gives each `db` test its own fresh database named `t_<uuid4 hex>` and drops it afterwards, so workers in several worktrees can share the server. When the server is unreachable, `db` tests fail (not skip) with a message naming `scripts/db-up`.
- Add `psycopg[binary]` (3.2 or later, below 4) as a runtime dependency.

Trust auth on a loopback-only port keeps any password out of the repo. CI uses the same DSN shape (S03).

## Acceptance Criteria

- [ ] `colima status` exits 0 on lux.
- [ ] Running `scripts/db-up` twice in a row exits 0 both times, and `docker ps -q --filter name=fire-exposure-testdb | wc -l` prints 1.
- [ ] The image reference in `scripts/db-up` is `postgis/postgis:17-3.5@sha256:<digest>`, and `docker image inspect` on it reports `Architecture` `amd64`.
- [ ] `docker port fire-exposure-testdb` shows only `127.0.0.1:55432`.
- [ ] A `db` test asserts `postgis_full_version()` returns a value and SRID 9473 exists in `spatial_ref_sys`; `uv run pytest -q -m db` passes.
- [ ] With the container stopped, `uv run pytest -q -m db` exits non-zero and its output contains `scripts/db-up`.
- [ ] Two `db` tests that each create the same table name both pass in one run.
- [ ] `docs/walkthroughs/01-test-database.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified against the worktree (.worktrees/st-c012, at main 8ff8146)

- Present and untracked: `scripts/db-up` (draft is correct, keep as is) and `docs/walkthroughs/01-test-database.md` (draft; needs the test-fixture and SRID sections updated). `scripts/scan-identity` and `scripts/scan-history` exist on main.
- Digest check: `postgis/postgis:17-3.5` index digest is `sha256:01a6a70e...`. The index lists `sha256:8dfee83d8bd4c2873dc4a233c13ba2799a44f2edb16a0552d58715917fac32ba` as linux/amd64 and `sha256:72f22bc5...` as an unknown/unknown attestation entry. So the digest in `scripts/db-up` is the amd64 manifest digest, not the index digest. No change needed. (`docker buildx` is not installed; the registry API was used.)
- Colima runs (aarch64, vz), container `fire-exposure-testdb` is Up on `127.0.0.1:55432->5432/tcp`. PostGIS 3.5.2, PROJ 7.2.1. Do not reinstall anything.
- `pyproject.toml` on main: `dependencies = ["openpyxl>=3.1,<4"]`, both markers (`live`, `db`) registered, `addopts = "--strict-markers -m 'not live'"`, mypy `files = ["src"]`. Do not touch markers. `tests/` has no conftest.py and no test_db_fixture.py. After this story the default `uv run pytest -q` runs db tests too, so the server must be up.
- EPSG:9473 literals, taken from PROJ with pyproj (not added as a dependency):
  - srtext (WKT1_GDAL): `PROJCS["GDA2020 / Australian Albers",GEOGCS["GDA2020",DATUM["Geocentric_Datum_of_Australia_2020",SPHEROID["GRS 1980",6378137,298.257222101,AUTHORITY["EPSG","7019"]],AUTHORITY["EPSG","1168"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","7844"]],PROJECTION["Albers_Conic_Equal_Area"],PARAMETER["latitude_of_center",0],PARAMETER["longitude_of_center",132],PARAMETER["standard_parallel_1",-18],PARAMETER["standard_parallel_2",-36],PARAMETER["false_easting",0],PARAMETER["false_northing",0],UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH],AUTHORITY["EPSG","9473"]]`
  - proj4text: `+proj=aea +lat_0=0 +lon_0=132 +lat_1=-18 +lat_2=-36 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs` (pyproj also emits a trailing `+type=crs`; drop it, as the stock rows do not carry it).

## Decision: per-test registration, not a template database

Each fresh `t_<hex>` database runs `CREATE EXTENSION IF NOT EXISTS postgis` and then the idempotent 9473 INSERT. Trade-off: that costs roughly a second or two per db test under amd64 emulation (CREATE EXTENSION loads about 8500 spatial_ref_sys rows). A template database (CREATE DATABASE ... TEMPLATE) would be faster, but it needs the template to be built once under a lock, and Postgres refuses to clone a template that has any other connection open, so several worktrees sharing one server would race and intermittently fail with "source database is being accessed by other users". With a handful of db tests, correctness under shared workers wins. Revisit with a template only if the db suite grows large (note this in the walkthrough Likely questions).

## Steps

1. `uv add "psycopg[binary]>=3.2,<4"` (pyproject.toml and uv.lock only).
2. `tests/conftest.py`: constants `DEFAULT_DSN`, `EPSG_9473_SRTEXT`, `EPSG_9473_PROJ4TEXT`, `REGISTER_EPSG_9473_SQL` (named, documented as reusable by st-3b45's 0001_base.sql); fixture `db_dsn` (function scope, yields DSN of a fresh database); autouse fixture `_require_db` that calls `request.getfixturevalue("db_dsn")` when the test carries the `db` marker. (Do not use `pytest_collection_modifyitems` + `usefixtures`: the fixture closure is computed at collection, so a marker added later may not apply. The autouse fixture is robust.) Unreachable server: `pytest.fail("PostGIS test database unreachable at host:port; run scripts/db-up first", pytrace=False)`. Teardown: `DROP DATABASE name WITH (FORCE)`, close connections.
3. `tests/test_db_fixture.py`: postgis version and SRID 9473 plus ST_Transform finite result; two same-table tests; database name pattern; cleanup check of earlier databases; non-db subprocess test for the unreachable server (fail not skip, names scripts/db-up).
4. `docs/walkthroughs/01-test-database.md`: update the draft (keep disk figures 25Gi/24Gi/22Gi), replace the stale SRID bullet, add fixture and registration sections inside the four H2 headings.
5. Acceptance run (the implementer runs, does not commit): `colima status`; `scripts/db-up; scripts/db-up; docker ps -q --filter name=fire-exposure-testdb | wc -l` gives 1; `grep -o 'postgis/postgis:17-3.5@sha256:[0-9a-f]\{64\}' scripts/db-up`; `docker image inspect --format '{{.Architecture}}' <ref>` gives amd64; `docker port fire-exposure-testdb` shows only `127.0.0.1:55432`; `uv run pytest -q -m db`; `docker stop fire-exposure-testdb; uv run pytest -q -m db` exits non-zero with `scripts/db-up` in output; then `scripts/db-up` to restore; `uv run pytest -q`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity` and `scripts/scan-history` exit 0.

## What each test proves

- `test_postgis_and_srid_9473`: pinned image has PostGIS; after registration SRID 9473 has exactly one row (auth EPSG:9473); ST_Transform of a WA point (Perth, 115.86 E, -31.95 N) from 4326 to 9473 returns finite coordinates, proving PostGIS resolves 9473 through PROJ.
- `test_register_is_idempotent`: running the registration SQL a second time leaves one row and no error (ON CONFLICT DO NOTHING).
- `test_same_table_a` / `_b`: each creates table `scratch`; both pass in one run, so each test has its own database.
- `test_database_name_and_cleanup`: `current_database()` matches `^t_[0-9a-f]{32}$`; later `test_previous_databases_dropped` shows earlier test databases are gone from `pg_database` (teardown drops).
- `test_unreachable_server_fails_naming_db_up` (unmarked, subprocess with an unreachable DSN): db tests fail rather than skip, and output names `scripts/db-up`. The unmarked outer test prevents recursion.

## Implementation Notes

- 2026-11-20T03:53:53.039Z: build-flow run wf_37ab0988-fd6 blocked in batch 0. Colima installed and running; scripts/db-up and a walkthrough draft exist uncommitted in the worktree. Finding: postgis/postgis:17-3.5 (amd64) spatial_ref_sys has no SRID 9473 (GDA2020 Australian Albers); it has 7844, 7855 and 3577, about 8500 rows. ST_Transform(...,9473) fails with 'Cannot find SRID (9473)'. A 17-3.6 container showed the same. The AC 'SRID 9473 exists in spatial_ref_sys' and design 'first migration asserts SRID 9473 exists' cannot pass on a stock image.
- 2026-11-20T07:22:18.533Z: Answer 2026-11-20: Jarrod approved option (a), register EPSG:9473 ourselves. The test-database setup inserts the spatial_ref_sys row idempotently after CREATE EXTENSION postgis (srid 9473, auth_name 'EPSG', auth_srid 9473, srtext and proj4text taken from PROJ for EPSG:9473, INSERT ... ON CONFLICT (srid) DO NOTHING), and the AC 'SRID 9473 exists in spatial_ref_sys' is checked after that registration; also assert ST_Transform of a WA point to 9473 succeeds. Checked 2026-11-20: the pinned image (PostGIS 3.5.2, PROJ 7.2.1) has EPSG:9473 in PROJ's proj.db but not in spatial_ref_sys, and PostGIS 3.6.4 lacks the row too, so an image bump does not help. The worktree's uncommitted scripts/db-up and docs/walkthroughs/01-test-database.md are earlier drafts; the branch is 18 commits behind main and is fast-forwarded at claim.
- 2026-11-20T07:38:07.930Z: build-flow run wf_6b8a1000-1be done: 222 passed (1 live deselected), ruff, format and mypy clean; -m db gives 6 passed; stopped-container run exits non-zero naming scripts/db-up; db-up twice exits 0 with one container; image Architecture amd64; docker port shows only 127.0.0.1:55432; scan-identity and scan-history exit 0. Per-test registration chosen over a template database (templates race across worktrees sharing one server). Known weak spot: the unreachable-server subprocess test's 'failed' check matches psycopg's 'connection failed' text because pytest reports fixture failures as ERROR; the non-zero exit, the scripts/db-up text and the no-skipped check carry the AC. A stray hand-edit of st-3b45 by a build agent was reverted and recorded as a CLI note instead. After this merges, the default uv run pytest -q needs scripts/db-up run first.

## Questions

- 2026-11-20T03:53:53.131Z: The stock postgis/postgis:17-3.5 image has no EPSG:9473 (GDA2020 Australian Albers) row in spatial_ref_sys, so the AC 'SRID 9473 exists in spatial_ref_sys' and the design's 'first migration asserts SRID 9473 exists' cannot pass. Options: (a) register 9473 ourselves: the S01 test fixture inserts the row (auth EPSG:9473, srtext/proj4text from PROJ) after CREATE EXTENSION, S04's 0001_base.sql inserts it idempotently and asserts ST_Transform to 9473 works, and the S01 AC is reworded to 'after registration'; (b) store in EPSG:3577 (GDA94 Australian Albers, present in the image), accepting a GDA2020-to-GDA94 datum shift of about 1.8 m; (c) something else. Which one?
