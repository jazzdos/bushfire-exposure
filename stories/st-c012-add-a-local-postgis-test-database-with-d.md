---
id: st-c012
title: Add a local PostGIS test database with db-up
type: chore
epic: st-6c8f
priority: P0
depends_on: []
touches: [scripts/db-up, tests/conftest.py, tests/test_db_fixture.py, pyproject.toml, uv.lock, docs/walkthroughs/01-*]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Implementation Notes

## Questions
