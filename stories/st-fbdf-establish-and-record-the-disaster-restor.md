---
id: st-fbdf
title: Establish and record the disaster restore into the live database
type: chore
priority: P3
depends_on: []
discovered_from: st-6ad4
touches: [docs/method.md, docs/runbooks/restore-local.md, docs/walkthroughs/74-poa-nonspatial.md, docs/walkthroughs/75-restore-live.md, stories/st-88bf-fail-the-restore-check-when-restored-for.md, stories/st-bad4-confirm-how-non-spatial-postal-area-code.md, stories/st-e9eb-keep-building-version-ids-stable-across.md, stories/st-fbdf-establish-and-record-the-disaster-restor.md, tests/test_poa_nonspatial.py, tests/test_restore_live.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-10
---

## Description

docs/runbooks/restore-local.md (st-6ad4) gives the disaster restore into the live database as an outline only, marked not yet exercised. No script exists for it. deploy/backup/restore-test.sh restores the newest dump into a scratch database with pg_restore --no-owner --no-privileges and tolerates errors on objects that depend on the ref schema, because the dump excludes ref and the dagster database. No record shows whether fire-exposure migrate, run after a ref reload, recreates the ref-dependent view and the three foreign keys that fail during that restore. st-6ad4 was documentation only with no luminosity contact, so this was described as it is and not resolved there.

## Acceptance Criteria

- [ ] A test or a dated record of a restore of a dump into an empty local database (scripts/db-up)
- [ ] followed by the ref reload and fire-exposure migrate
- [ ] lists every object missing after pg_restore and whether migrate recreates it.
- [ ] docs/runbooks/restore-local.md states the live-restore steps that the record supports
- [ ] including any command needed to recreate objects migrate does not
- [ ] with the record's date; it still reads not yet exercised for luminosity unless an ops-log entry records a live restore.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Findings from exploring the worktree (verified)

- `docs/runbooks/restore-local.md` has Part A (restore-test) and Part B (disaster restore, outline, unexercised). Its `## Last exercised` section is a 2026-11-22 ops-log link for Part A. `tests/test_runbooks.py` only pins `restore-offsite.md` and `rotate-key.md` to exactly `not yet exercised`, so for restore-local.md the section must stay a date plus an existing ops-log link (it already is). The story and orchestrator context say it should "still read not yet exercised for luminosity": the existing text says "The disaster restore has not been run", which satisfies that in prose. The implementer must NOT change the Last exercised section to the bare phrase (that would drop Part A's exercised record) and must not add an ops-log entry; the local record date (2026-12-10) goes in Steps and Check it worked.
- Host has docker but no `pg_dump`, `pg_restore` or `psql`. The test database is the container `fire-exposure-testdb` (`scripts/db-up`), reachable on 127.0.0.1:55432 with trust auth. The tools must be run with `docker exec -i fire-exposure-testdb pg_dump ...` (same shape as `deploy/backup/lib.sh` `pg`, which uses `docker exec -i <cid> "$@"`). Inside the container use `-U postgres` over the local socket.
- `tests/conftest.py` gives `admin_dsn()`, `fresh_database(admin)` (creates `t_<uuid>` db with postgis plus SRID 9473 row, drops it with FORCE) and an autouse fixture that gives every `@pytest.mark.db` test a fresh `db_dsn` database. `tests/exposure_helpers.py` has `migrated`, `add_building_version`, `add_building`, `mark_loaded`, `add_hotspot`, `seed_hand_fixture`, `start_run`, etc. `tests/test_cli_ref_load_abs.py` shows the `ref load-abs` fixture options (`--mb`, `--poa`, `--counts`, `--allocation`, `FIXTURES`, `SHP_DIR`) and `tests/test_load_buildings.py` / `tests/test_cli_ref_load_osm.py` show how `ref load-osm` is driven from a fixture PBF (needs osmium; skip via the existing helper if absent).
- Migrations: `0001_base.sql` creates schema `ref`; `1301`, `1401`, `1501`, `1601` create ref tables, the `ref.building_current` view and `ref.static_heat_source`; `1701` redefines `mart.exposure_current` (joins `ref.building_version`); `1601` and `1801` have mart foreign keys to `ref.building_version`. `fire-exposure migrate` (`src/fire_exposure/cli/migrate.py`, `fire_exposure.db.migrate`) skips every version already in `meta.schema_migrations`, and that table is in the dump. So the expected result, to be confirmed by the real run and not assumed, is that migrate is a no-op after the restore and recreates nothing; the `ref` schema does not exist; `ref load-abs` and `ref load-osm` fail on the missing schema.
- A candidate route to test as well: migrate an empty database first (creates ref and all else), reload ref, then `pg_restore --clean --if-exists --no-owner --no-privileges`. The implementer measures whether this leaves every object present. If it works it is the command the runbook describes; it changes no source code.

## Steps

1. Batch 1, task `restore-live-test`: write `tests/test_restore_live.py` (db-marked, real pg_dump and pg_restore through `docker exec -i fire-exposure-testdb`, uniquely named scratch databases `t_restore_<uuid hex>` created and dropped by the test, never touching the shared test database). It builds a source database (migrated, seeded with ref, core, mart and meta rows), dumps it exactly as `deploy/backup/backup.sh` does (`pg_dump -Fc -n meta -n core -n mart -U postgres <db>`), restores into an empty scratch database with only the postgis extension (as `restore-test.sh` does), then runs scenario A (ref reload attempt via the fire-exposure CLI with fixtures, then migrate) and records an object inventory diff. It also runs scenario B (the candidate route) and asserts it is complete. The module docstring holds the dated record (2026-12-10).
   - Proves: which objects are missing after `pg_restore` (every ref schema object, ref.building_current, the mart.exposure_current view, and the foreign keys, with exact names from the run); that the pg_restore errors are all ref-related (same tolerance as restore-test.sh); whether `migrate` recreates any of them; whether the candidate route restores a complete database with matching row counts.
2. Batch 2, task `restore-live-docs`: rewrite Part B of `docs/runbooks/restore-local.md` from the recorded result, with the record date 2026-12-10 and the test path, keep `## Last exercised` valid and Part B marked as not exercised on luminosity; add `docs/walkthroughs/75-restore-live.md`.
   - Proves (via `tests/test_runbooks.py`): headings, cited commands and paths exist, style rules, ssh quoting, Last exercised link valid.
3. Final verification by the orchestrator: `uv run pytest -q` (full), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history`. If the real run shows `migrate` does not recreate objects, report that as a finding (a separate story should make `migrate` or a script handle it); do not change migrations, `deploy/backup/*.sh` or src in this story.

## Implementation Notes

- 2026-12-10T14:41:08.434Z: Lease heartbeat: st-fbdf work running in the orchestrator session.
- 2026-12-10T15:21:09.301Z: Lease heartbeat: st-fbdf work running in the orchestrator session.
- 2026-12-10T16:01:10.092Z: Lease heartbeat: st-fbdf work running in the orchestrator session.
- 2026-12-10T16:41:11.148Z: Lease heartbeat: st-fbdf work running in the orchestrator session.
- 2026-12-10T17:09:35.372Z: Built by build-flow wf_ff1c7dc7-f4d, committed 708a48c. Final verification: pytest 1746 passed, 1 skipped, 3 deselected; ruff check, ruff format --check and mypy clean; both identity scans print nothing. Record (local testdb, 2026-12-10): restore into an empty database loses the ref schema, ref.building_current, mart.exposure_current, three mart FKs to ref.building_version and SRID 9473; migrate prints no migrations to apply; ref load-abs and load-osm fail. Migrate, reload ref, then pg_restore --clean --if-exists --no-owner --no-privileges restores every object and row with exit 0. Part B of restore-local.md follows that route and is marked not run on luminosity. Findings filed: st-88bf (restore-test.sh tolerance hides lost FKs), st-e9eb (building version ids must survive the ref reload).
- 2026-12-10T17:21:11.526Z: Lease heartbeat: st-fbdf work running in the orchestrator session.
- 2026-12-10T18:01:11.873Z: Lease heartbeat: st-fbdf work running in the orchestrator session.
- 2026-12-10T18:41:12.864Z: Lease heartbeat: st-fbdf work running in the orchestrator session.

## Questions
