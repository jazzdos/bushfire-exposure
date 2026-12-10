# 77 Restore inventory check

## What changed

- `deploy/backup/restore-test.sh`: after `pg_restore` it compares an object inventory of the source database with the restored scratch database and fails when an object is missing. A new option, `--prep-sql FILE`, runs a SQL file in the scratch database before the restore. New environment variables `FIRE_EXPOSURE_RESTORE_SOURCE_DB` (default `exposure`) and `FIRE_EXPOSURE_RESTORE_SCRATCH` (default `exposure_restore_test`) name the two databases. The tolerance for `pg_restore` error blocks that mention `ref` is unchanged, and the final PASS line is unchanged.
- `deploy/backup/inventory.sql`: the inventory query, one line per constraint, view and sequence in the schemas `meta`, `core` and `mart`, with a last column that marks objects that depend on `ref`.
- `deploy/backup/install.sh`: installs `inventory.sql` next to `row-counts.sql`.
- `tests/test_restore_live.py`: db-marked tests that run the script, including the st-fbdf B2 case rehearsed with `--prep-sql`.
- `docs/runbooks/restore-local.md`: Part A describes the inventory check and its new output lines, and Part B says the script now fails the B2 case and points at `deploy/backup/inventory.sql`.
- `docs/architecture.md`: the restore-test bullet and the list of files `install.sh` copies.
- No change to `src/`, `infra/` or migrations. The changed script is not shipped to luminosity by this story: it gets it only after `deploy/backup/install.sh` is run there.
- The number is 77 because 72, 74, 75 and 76 are on main and 73 is held by st-d8eb.

## Why

The st-fbdf B2 and B3 runs lost three foreign keys from the mart tables to `ref.building_version`. `pg_restore` printed 3 errors, all mentioning `ref`, and row counts matched, so the script tolerated every error and passed a bad restore.

The alternative, dropping the `ref` tolerance, was rejected. The dump leaves `ref` out, so every nightly run prints 4 errors that mention `ref` and would fail. The inventory check keeps the tolerance for those 4 objects only when the scratch database has no `ref` schema. With a `ref` schema present, a missing object fails.

## How to check

```
uv run pytest -q tests/test_restore_live.py tests/test_runbooks.py tests/test_architecture_doc.py
scripts/scan-identity
scripts/scan-identity --history
```

Expected: all tests pass (the db-marked ones need Colima and `scripts/db-up`), and the two scans print nothing.

## Likely questions

- **Why does the nightly run still pass with 4 `ref` errors?** The dump has no `ref` schema, so the 3 foreign keys and the view `mart.exposure_current` cannot be restored. The inventory reports them as `tolerated` and the line reads `restore-test: inventory <S> objects in source, 0 missing, 4 tolerated (depend on ref)`. The PASS line is unchanged.
- **Why is the inventory compared with the live source and not the dump?** The sidecar holds row counts only, so the script has no stored inventory to compare with. The inventory comes from the live source database even when row counts use the sidecar. A false fail looks like a FAIL line with `  missing constraint ...` or `  missing view ...` for an object that a migration added after the dump was taken. Check the ops-log for a later migration before treating it as a bad dump.
- **Why does `--prep-sql` exist?** To rehearse a restore into a database that already has `ref`, which is the Part B route, without touching a live database. The tests use it to reproduce the B2 case: `ref` present, no building version loaded, 3 errors that all mention `ref` and are tolerated by the error rule, 3 foreign keys missing, row counts equal, and the run now fails.
- **What is not covered?** Shipping the script to luminosity, which needs `deploy/backup/install.sh` there. The B3 case (a building version loaded under a different id) is not run through the script. A source that gained objects after the dump is a known false fail, described above.
