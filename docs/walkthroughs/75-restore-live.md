# 75 Restore live

## What changed

- `tests/test_restore_live.py`: a local test of the live-restore question. It seeds a source database in the test PostGIS container (`fire-exposure-testdb`), dumps it as `deploy/backup/backup.sh` does (`pg_dump -Fc -n meta -n core -n mart`), restores the dump into scratch databases named `t_restore_<uuid>` and checks the result. Each scratch database is dropped at the end. Its module docstring is the dated record (2026-12-10) of what it found. It needs Colima and `scripts/db-up`, and skips when the container is not there.
- `docs/runbooks/restore-local.md`: Part B is rewritten from an outline with two open questions into the steps the record supports, with the exact commands. The Last exercised section is unchanged: the 2026-11-22 ops-log link is for Part A, and the disaster restore is still stated as not run on luminosity.
- This file.
- Recorded result:
  - After a plain `pg_restore` of a meta/core/mart dump into an empty database, the `ref` schema, its 8 tables, `ref.building_current`, `mart.exposure_current` and three foreign keys to `ref.building_version` are missing, and SRID 9473 is not registered.
  - `fire-exposure migrate` recreates none of it. It prints `no migrations to apply`, because the dump's `meta.schema_migrations` lists every migration as applied. `ref load-abs` and `ref load-osm` fail.
  - Running `fire-exposure migrate` and the `ref` loads first, then `pg_restore --clean --if-exists --no-owner --no-privileges`, gives a database whose object inventory and row counts equal the source's.
  - That route loses the 3 foreign keys if the reloaded `ref.building_version` does not carry the same version id, and `restore-test.sh` would tolerate the errors.
- No migration, `deploy/backup` script or file under `src/` is changed. The numbers 73 and 74 belong to other stories.

## Why

Part B of the runbook was an outline. It could not say how `ref` comes back after a disaster restore, because the dump holds no `ref` schema and `restore-test.sh` tolerates every `pg_restore` error that mentions `ref`. Nothing recorded whether `fire-exposure migrate` would recreate the missing objects. The test answers that against a real PostGIS, and the runbook now states the answer instead of two open questions.

## How to check

```
uv run pytest -q tests/test_restore_live.py tests/test_runbooks.py
```

Expected: every test passes. The first file needs Colima and `scripts/db-up`. `tests/test_runbooks.py` checks the runbook headings, the Last exercised line, that every `fire-exposure` command and `deploy/` or `scripts/` path cited in code exists, that each `ssh luminosity` is followed by a quoted command, and the style rules.

To read the record, open the module docstring at the top of `tests/test_restore_live.py`. Each bullet of scenario A and each variant (B1 to B3) of scenario B has a test below it that asserts the statement. Part B of `docs/runbooks/restore-local.md` repeats the result in the order a person would run it.

## Likely questions

- **Why only the local test database?** Nothing may touch the live database or interrupt luminosity jobs for a test. The restore commands run in the same kind of PostGIS container (PostgreSQL 17, PostGIS 3.5) with the same `pg_restore` options as `restore-test.sh`. Part B has not been run on luminosity, and the runbook says so.
- **Why does migrate not recreate the objects?** The restored `meta.schema_migrations` lists all 13 migrations as applied, so the runner skips them. It also does not run `0001_base.sql` again, which is why SRID 9473 is missing too.
- **What would change the behaviour?** A separate story. Either `fire-exposure migrate` or a new script would have to create `ref` before a restore, and would have to handle the building version id so the three foreign keys survive. This story changes no migration or script, so the runbook gives the migrate-first route as commands instead. The id part was added later by [walkthrough 79](79-restore-version-ids.md): `ref load-osm --version-id`.
- **What is not tested on luminosity?** All of Part B. Also unknown even locally: how long the `ref` reload takes and how large its downloads are, whether `ref load-osm --version-id` works on luminosity and with two versions in one reload (one version is covered locally by test case B4, see [walkthrough 79](79-restore-version-ids.md)), what to do after a `pg_restore` that lost the foreign keys, and the loss of the `dagster` database.
