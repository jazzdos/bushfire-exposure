---
id: st-88bf
title: Fail the restore check when restored foreign keys or views are missing
type: bug
priority: P2
depends_on: []
discovered_from: st-fbdf
touches: [AGENTS.md, deploy/backup/install.sh, deploy/backup/inventory.sql, deploy/backup/restore-test.sh, docs/architecture.md, docs/runbooks/restore-local.md, docs/walkthroughs/77-restore-inventory-check.md, docs/walkthroughs/78-agents-purpose.md, stories/st-2826-reword-the-agents-md-purpose-sentence-th.md, stories/st-88bf-fail-the-restore-check-when-restored-for.md, tests/test_readme_links.py, tests/test_restore_live.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-11
---

## Description

deploy/backup/restore-test.sh tolerates every pg_restore error that mentions ref because the nightly dump leaves out the ref schema. tests/test_restore_live.py (st-fbdf) shows that a restore where ref.building_version is missing or was reloaded with different version ids loses the three mart foreign keys to ref.building_version (exposure_computed exposure_history and exposure_history_version) with errors that all mention ref. The row counts still match so restore-test.sh reports success. ref.building_current and mart.exposure_current can also be missing with no pg_restore error. The fix belongs in the restore check not in st-fbdf which was limited to tests and runbook text. Add an object inventory comparison (constraints views and sequences in meta core and mart) between the source and the restored database or an equivalent count so a lost foreign key fails the check.

## Acceptance Criteria

- [ ] restore-test.sh exits non-zero when a restored database lacks a foreign key or view that the source database has
- [ ] A db-marked test reproduces the st-fbdf B2 case and shows the check failing
- [ ] The tolerated-error rule for errors that mention ref stays in place for the ordinary nightly test
- [ ] docs/runbooks/restore-local.md Check it worked names the new failure

## Implementation Plan

# st-88bf plan: fail the restore check when restored foreign keys or views are missing

## Verified against the worktree (.worktrees/st-88bf, branch story/st-88bf)

- `deploy/backup/restore-test.sh` exists. It restores a dump into the scratch database `exposure_restore_test`, which it drops and recreates with only postgis. It tolerates every pg_restore error block that mentions `ref` and compares per-table row counts. Nothing compares constraints, views or sequences.
- `tests/test_restore_live.py` exists (st-fbdf, merged). It has the B2 and B3 cases, `INVENTORY_SQL`, `error_blocks()`, `run_in_container()` against the container `fire-exposure-testdb`, a module-scoped `source` fixture (a seeded source database, dumped as `backup.sh` does) and the `Source` dataclass. `restore-test.sh` itself is not run by any test.
- `docs/runbooks/restore-local.md` exists. Part A step 2 and the Part B bullet "`restore-test.sh` would tolerate all 3 errors" describe the gap. Check it worked is the section to extend.
- `deploy/backup/install.sh` installs `row-counts.sql` explicitly, so any new SQL file must be added there. `docs/architecture.md` lines about `install.sh` (~241) and the restore test (~248) describe the file list and behaviour.
- `restore-offsite.md` and `alerts.md` quote the final PASS line as `restore-test: PASS dump <name>, basis sidecar, <N> tables`. Keep that line byte-for-byte; add the inventory result as a separate earlier line.
- Walkthrough numbers: main has 70-72, 74-76. 73 is held by st-d8eb. The next free number is 77 (AGENTS.md requires `docs/walkthroughs/NN-<slug>.md` per story).
- Out of scope per the orchestrator: shipping the changed script to luminosity. Do not run anything on luminosity.

## Design

The ordinary nightly restore has no `ref` schema, so 3 FKs and `mart.exposure_current` are always absent from it. A plain inventory diff would fail every night. The rule, applied after pg_restore:

1. Take an inventory of the source database (default `exposure`, override `FIRE_EXPOSURE_RESTORE_SOURCE_DB`) and of the scratch database: constraints (all kinds except not-null), views (including materialized) and sequences in `meta`, `core` and `mart`. Each line is `<kind> <name> <dep>`, with `<name>` as `schema.table.constraint` or `schema.object`, and `<dep>` is `ref` when the object depends on the `ref` schema (an FK whose referenced table is in `ref`, or a view that depends on a `ref` relation, transitively through views) and `-` otherwise.
2. If the scratch database has no `ref` schema (the nightly case; `ref` is outside the dump), a source object missing from the restore is tolerated only when its dep is `ref`. If the scratch database has a `ref` schema, nothing is tolerated.
3. Any other source object missing from the restore is a failure. Extras in the restore are ignored.
4. The pg_restore error tolerance for blocks mentioning `ref` is unchanged. The inventory check is what catches B2 and B3 (all errors mention ref, so they stay tolerated, and the run still fails).

To make B2 testable through the script, add two small hooks, both defaulting to current behaviour:

- env `FIRE_EXPOSURE_RESTORE_SOURCE_DB` (default `exposure`) and `FIRE_EXPOSURE_RESTORE_SCRATCH` (default `exposure_restore_test`), same style as `FIRE_EXPOSURE_BACKUP_DIR` in backup.sh.
- option `--prep-sql FILE`: run FILE with psql (`ON_ERROR_STOP=1`) in the scratch database after `CREATE EXTENSION postgis` and before pg_restore, for rehearsing a restore into a database that already has `ref`. The file must exist or the script exits 2.

New output lines (the PASS/FAIL final lines keep their format; FAIL reasons gain one entry):

- `restore-test: inventory <S> objects in source, <M> missing, <T> tolerated (depend on ref)`
- `  missing <kind> <name>` (first 20) and `  tolerated <kind> <name>` (first 10)
- FAIL reason text: ` <M> objects missing from the restored database;` and ` 0 objects in the source inventory;` when S is 0.

Basis caveat to document: the inventory is taken from the live source database even when row counts use the sidecar, so a migration that shipped after the dump can make a correct restore fail with a named missing object; the operator then checks the ops-log.

## Steps

### Batch 1: code and tests (TDD)

1. Write failing tests first in `tests/test_restore_live.py` (db-marked, module already has `pytestmark = pytest.mark.db`):
   - Add `database: str` to the `Source` dataclass and set it from the fixture (`conninfo_to_dict(dsn)["dbname"]`).
   - Helper `script_copy(tmp_path)`: copy `restore-test.sh`, `row-counts.sql` and `inventory.sql` from `deploy/backup/` into a temp dir, write a `lib.sh` there whose `pg()` is `docker exec -i fire-exposure-testdb "$@"`, chmod 0755 the script. Helper `run_restore_test(script, dump, source_db, scratch, *extra, tmp_path)` runs it with `bash` and env `FIRE_EXPOSURE_RESTORE_SOURCE_DB`, `FIRE_EXPOSURE_RESTORE_SCRATCH` (a unique `t_restore_<uuid>` name) and `TMPDIR`, captures text output, timeout 300. After each run assert the scratch database is gone.
   - Helper `ref_schema_prep(source, tmp_path)`: `pg_dump -s -n ref --no-owner --no-privileges -U postgres <source.database>` through `run_in_container(stdout=file)`, giving a plain-SQL ref schema with no rows (B2: ref present, no building version loaded).
   - `test_inventory_sql_flags_only_ref_dependent_objects`: run `inventory.sql` on the source via `run_in_container(["psql","-U","postgres","-d",db,"-At","-F"," ","-v","ON_ERROR_STOP=1","-f","-"], stdin=...)` (needs a small stdout-capture variant or `subprocess` directly). Assert the lines with dep `ref` are exactly the 3 `MART_FOREIGN_KEYS` constraints (as `constraint mart.<table>.<name> ref`) and `view mart.exposure_current ref`; every other line ends in `-`; no line names a `ref.` object; kinds are only constraint, view, sequence.
   - `test_restore_test_passes_the_ordinary_nightly_case`: no prep, explicit dump path. Exit 0; output has `4 tolerated pg_restore errors mentioning ref`, an inventory line with `0 missing, 4 tolerated`, and a last line starting `restore-test: PASS dump source.dump, basis live`. Proves the tolerated-error rule and the ref-dependent allowance are intact.
   - `test_restore_test_fails_when_ref_is_present_but_building_version_is_empty` (B2): `--prep-sql <ref schema dump>`. Exit non-zero; output has `3 tolerated pg_restore errors mentioning ref` (errors still tolerated), `  missing constraint mart.exposure_computed.exposure_computed_building_version_id_fkey` and the other two FK names, no `missing view`, no `DIFF` in the table, and a last line starting `restore-test: FAIL` containing `3 objects missing`. Proves the st-fbdf B2 case now fails.
   - `test_restore_test_fails_when_ref_exists_without_the_view_dependencies`: `--prep-sql` file containing only `CREATE SCHEMA ref;`. Exit non-zero; output names `missing view mart.exposure_current` and the 3 FKs; FAIL line contains `4 objects missing`. Proves a missing view fails.
   - `test_restore_test_rejects_a_missing_prep_sql_file`: exit 2 and a message naming the file; no scratch database created.
   - Extend the module docstring with a short 2026-12-11 paragraph: restore-test.sh now compares the inventory (st-88bf) and B2 and B3 fail it.
   Run them and confirm they fail for the right reason (`inventory.sql` missing, unknown option).
2. Create `deploy/backup/inventory.sql`. Header comment in the style of `row-counts.sql`, with the psql invocation. A recursive CTE `ref_dep(oid)` seeds every relation in schema `ref` and adds views whose `pg_rewrite` rule depends (`pg_depend`, `classid = 'pg_rewrite'::regclass`, `refclassid = 'pg_class'::regclass`) on a relation already in the set. Three UNION ALL branches over schemas `meta`, `core`, `mart`:
   - constraints from `pg_constraint` joined to `pg_class` and `pg_namespace`, `contype <> 'n'`, name `schema.table.conname`, dep true when `confrelid` is a relation in schema `ref`;
   - views from `pg_class` with `relkind IN ('v','m')`, dep true when the oid is in `ref_dep`;
   - sequences with `relkind = 'S'`, dep false.
   Output `kind || ' ' || name || ' ' || (CASE WHEN dep THEN 'ref' ELSE '-' END)`, ordered. Add `install -m 0644 "$deploy/backup/inventory.sql" "$lib/inventory.sql"` to `deploy/backup/install.sh` next to the row-counts line. Run the inventory test and make it pass.
3. Edit `deploy/backup/restore-test.sh`:
   - Replace the `for arg in "$@"` loop with a `while`/`shift` loop that also takes `--prep-sql FILE` (exit 2 with `restore-test: --prep-sql needs an existing file` if the file is missing). Set `source_db="${FIRE_EXPOSURE_RESTORE_SOURCE_DB:-exposure}"` and `scratch="${FIRE_EXPOSURE_RESTORE_SCRATCH:-exposure_restore_test}"`. Replace the literal `row_counts exposure` with `row_counts "$source_db"`.
   - Add `inventory() { pg psql -U postgres -d "$1" -At -F ' ' -v ON_ERROR_STOP=1 -f - < "$here/inventory.sql" | LC_ALL=C sort; }`.
   - After `CREATE EXTENSION postgis`, run the prep file if given: `pg psql -U postgres -d "$scratch" -v ON_ERROR_STOP=1 -f - < "$prep_sql"`.
   - After the row-count comparison setup, compute `source_inv="$(inventory "$source_db")"`, `restored_inv="$(inventory "$scratch")"` and `ref_present` (`SELECT count(*) FROM pg_namespace WHERE nspname = 'ref'` in the scratch database, `< /dev/null`). An awk pass over `E`/`R`-tagged lines (same pattern as the existing table awk) emits one `missing`/`tolerated` line per source object absent from the restore, with the dep flag deciding tolerated only when `ref_present` is 0. Count missing, tolerated and source objects; print the inventory line and the detail lines as specified above; append the reasons. Capture pipelines into variables and print from the main shell, as the existing code does.
   - Update the header comment: the ref-error tolerance stays, the inventory check is added, the new env vars and `--prep-sql`. Keep the PASS and FAIL summary formats, with the FAIL reasons gaining the new entry.
   Make the tests pass. Run `shellcheck deploy/backup/restore-test.sh deploy/backup/install.sh` if shellcheck is installed.
4. Run `uv run pytest -q tests/test_restore_live.py tests/test_deploy_config.py tests/test_backup_prune.py`, then `uv run ruff check && uv run ruff format --check && uv run mypy`.

### Batch 2: docs (after batch 1, because it quotes the script's output)

5. `docs/runbooks/restore-local.md` (keep every heading; no em dashes; every cited path and command must exist; `tests/test_runbooks.py` enforces this):
   - Part A step 2: the script also compares an object inventory (constraints, views and sequences in meta, core and mart) of the source database with the scratch database. Objects that depend on `ref` (the 3 mart foreign keys and `mart.exposure_current`, 4 on 2026-11-22) are tolerated only because the scratch database has no `ref` schema. Any other missing object fails. Options line: add `--prep-sql FILE` and the two env overrides. State the basis caveat (inventory is from the live source even with the sidecar; a migration shipped after the dump can make a correct restore fail with a named object).
   - Part B bullet about `restore-test.sh` tolerating the 3 errors: say the errors are still tolerated by the script, but its inventory check now fails when `ref` is present and the foreign keys are missing (`--prep-sql`, tested in `tests/test_restore_live.py`); for the live route any pg_restore error is still a failure.
   - Check it worked, Part A: add the inventory line to the expected output (`restore-test: inventory <S> objects in source, 0 missing, 4 tolerated (depend on ref)`) and name the new failure: a FAIL line containing `<M> objects missing from the restored database`, preceded by `  missing constraint ...` or `  missing view ...` lines. Stop and report; do not retry. Part B: replace "How to produce the object inventory on luminosity is not scripted" with: the query is `deploy/backup/inventory.sql`, run it with psql on the live and restored databases and compare (the ref-dependent flag column can be ignored there, since ref is present).
   - Do not change `## Last exercised`. Add one sentence in Before you start or Part A that the inventory check is in the repo and runs on luminosity only after `deploy/backup/install.sh` is run (not part of this story, not run).
6. `docs/architecture.md`: add `inventory.sql` to the install file list (~line 241) and the inventory comparison to the restore-test bullet (~line 248). Run `uv run pytest -q tests/test_architecture_doc.py tests/test_runbooks.py` and fix any pinned text.
7. Add `docs/walkthroughs/77-restore-inventory-check.md` with H2 sections What changed, Why, How to check, Likely questions (style of `76-agents-board-convention.md`; say the number is 77 because 72, 74, 75 and 76 are on main and 73 is held by st-d8eb). How to check: `uv run pytest -q tests/test_restore_live.py tests/test_runbooks.py`, `scripts/scan-identity`, `scripts/scan-identity --history`. Likely questions: why the nightly still passes with ref errors, why the inventory comes from the live source, why `--prep-sql` exists, what it did not cover (luminosity shipping).
8. Final gates: `uv run pytest -q` (Colima and `scripts/db-up` must be running), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history`.

## Implementation Notes

## Questions
