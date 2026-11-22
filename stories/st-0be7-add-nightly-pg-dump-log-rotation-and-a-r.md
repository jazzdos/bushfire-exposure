---
id: st-0be7
title: "Add nightly pg_dump, log rotation and a restore test"
type: chore
epic: st-06c6
priority: P2
depends_on: [st-66d1]
touches: [deploy/backup/backup.sh, deploy/backup/discord-post.sh, deploy/backup/install.sh, deploy/backup/lib.sh, deploy/backup/prune.py, deploy/backup/restore-test.sh, deploy/backup/row-counts.sql, deploy/logrotate/fire-exposure.conf, deploy/systemd/fire-exposure-backup.service, deploy/systemd/fire-exposure-backup.timer, deploy/systemd/fire-exposure-logrotate.service, deploy/systemd/fire-exposure-logrotate.timer, deploy/systemd/fire-exposure-restore-test.service, deploy/systemd/fire-exposure-restore-test.timer, docs/handoffs/2026-11-standards-inventory-backups.patch, docs/ops-log.md, docs/walkthroughs/26-backups.md, tests/test_backup_prune.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-22
---
## Description

Design section 7 (Backups). Raw NRT files and `mart.exposure_history` are in the irreplaceable tier (STANDARDS section 9: 3-2-1 copies and quarterly restore tests). This story makes the local copy and the restore tests; S37 makes the off-site copy.

- A systemd user timer on luminosity runs `docker compose -p fire-exposure exec -T postgis pg_dump -Fc -n meta -n core -n mart -U postgres exposure` nightly to `/mnt/data/fire-exposure/curated/pgdump/YYYY-MM-DD.dump` (the host has no `pg_dump`), keeps 14 daily and 8 weekly dumps, and alerts to Discord on failure.
- A restore script restores the newest dump into a scratch database inside the same container and compares row counts per table. Run it once now, and add a quarterly timer (`OnCalendar=quarterly`) that runs it and posts the result to Discord; the walkthrough notes that each quarterly result also needs an ops-log line.
- A logrotate stanza covers `~/logs/fire-exposure`.
- Records: ops-log entry and a standards inventory patch (epic E0).

## Acceptance Criteria

- [ ] `systemctl --user list-timers` on luminosity lists the dump timer and the quarterly restore timer, and one dump run produced a dump file.
- [ ] Restoring that dump into a scratch database gives the same row count per table as the source; both are in the ops-log entry.
- [ ] A unit test of the prune function on a list of file names keeps exactly 14 daily and 8 weekly dumps.
- [ ] `logrotate -d` on the stanza reports no errors.
- [ ] An ops-log entry exists, and `git apply --check` of the inventory patch against a fresh clone of the standards repo exits 0.
- [ ] `docs/walkthroughs/26-backups.md` exists with the four walkthrough headings.

## Implementation Plan

## Findings from exploring the worktree and luminosity (read-only)

- Prerequisite st-66d1 has merged. The stack is live on luminosity as compose project `fire-exposure`, with `fire-exposure.service` and `fire-exposure-alert@.service` installed by `deploy/ship.sh`. `docs/ops-log.md` has the first-deploy entry, and `docs/handoffs/` has the deploy inventory patch.
- `docker compose -p fire-exposure exec -T postgis psql -U postgres -d exposure` works on luminosity with only `-p`. There is no compose file, env or password, because the local socket is trusted. So `backup.sh` needs no secrets.
- luminosity has python3 3.12, `/usr/sbin/logrotate` 3.21 and `systemd --user` with linger. `/usr/bin/pg_dump` exists on the host, contrary to the story. The container's `pg_dump` is still the right one because it matches server 17; the walkthrough should say this.
- `/mnt/data/fire-exposure` is owned by the login user. `curated/pgdump` does not exist yet, and `backup.sh` creates it.
- Timezone is Australia/Melbourne. Existing media timers and `media-failure@.service` show the convention (oneshot, `OnFailure=`, `Persistent=true`).
- The database has schemas `meta`, `core`, `ref` and `mart`, and extensions `postgis` and `plpgsql`. The extension lives in `public`, which `-n meta -n core -n mart` does not dump, so the scratch DB needs `CREATE EXTENSION postgis` before restoring.
- **Known restore wrinkle.** FKs and views in `mart` reference `ref.building_version` and `ref.building` (migrations 1601, 1801, 1701). `ref` is not in the dump, so `pg_restore` will report errors for those FKs and views. Table data still loads. The restore script must tolerate errors that mention `ref` and fail on any other error. Run the real restore once and record exactly which errors appeared.
- `mypy` is configured for `src` only. `ruff check` and `ruff format --check` cover the whole repo, so `deploy/backup/prune.py` and the tests must be ruff clean.
- `deploy/ship.sh` is not in the story's `touches`, so it is not changed. A new `deploy/backup/install.sh` installs scripts, units and the logrotate config to stable user paths on luminosity, independent of `current`. The scripts run before this branch is merged, so they cannot live under `current/`.
- Design decisions:
  - **Unit names.** The two timers are `fire-exposure-backup.timer` and `fire-exposure-restore-test.timer`, as the story names them. A third pair, `fire-exposure-logrotate.{service,timer}`, runs the user-level logrotate. It is a new file in the same directory, slightly outside the touches glob.
  - **Row counts for the quarterly restore.** The source database changes after the nightly dump, so comparing a months-old restore to live counts would false-fail. `backup.sh` therefore records per-table counts around the dump in a sidecar `YYYY-MM-DD.counts`, and `restore-test.sh` compares against the sidecar. A `--live` flag compares against live source counts instead, used for the first run, when nothing is loading.
  - **Failure alerts.** Backup and logrotate services use `OnFailure=fire-exposure-alert@%n.service`. The restore-test service also posts its own PASS or FAIL summary to Discord. On a FAIL both fire, which is acceptable.

## Steps

1. **Batch 1, T1: `deploy/backup/prune.py` and `tests/test_backup_prune.py` (TDD).**
   - `prune(names, daily=14, weekly=8)` is a pure function over file names. It handles names matching `^\d{4}-\d{2}-\d{2}\.dump$` only, and other names are in neither list.
     - Daily set: the 14 newest dates.
     - Weekly set: group the remaining dumps by ISO week, keep the newest dump of each group, and take the 8 newest groups.
     - It returns a result with sorted `keep` and `delete` lists.
   - A `main(argv)` takes `DIR [--dry-run]`, deletes each deleted dump and its `.counts` sidecar, and prints "kept N, deleted M".
   - Tests, loading the module by path with `importlib`:
     - **Exact retention.** 200 consecutive daily names keep exactly 22: the newest 14 and 8 older dumps from 8 distinct ISO weeks.
     - **Short and gappy input.** Fewer than 14 names are all kept. Gaps and a missing Sunday still give 14 plus 8.
     - **Robustness.** Input order does not matter. Pruning the kept list again deletes nothing. Junk names such as `notes.txt` and `2026-11-22.dump.tmp` are untouched.
     - **CLI.** On a temp directory, real runs remove deleted dumps and their sidecars, and `--dry-run` removes nothing.
2. **Batch 2, T2: scripts, units, logrotate, install script and static tests.**
   - Files, all under `deploy/`:
     - `backup/backup.sh`
     - `backup/row-counts.sql`
     - `backup/restore-test.sh`
     - `backup/discord-post.sh`
     - `backup/install.sh`
     - `systemd/fire-exposure-backup.{service,timer}`
     - `systemd/fire-exposure-restore-test.{service,timer}`
     - `systemd/fire-exposure-logrotate.{service,timer}`
     - `logrotate/fire-exposure.conf`
   - Tests are appended to `tests/test_backup_prune.py`. They use a stub `docker` on PATH, a temp `HOME` and a stub `systemctl`. Nothing reaches luminosity.
     - `backup.sh` calls `pg_dump -Fc -n meta -n core -n mart -U postgres exposure` through `docker compose -p fire-exposure exec -T postgis`, writes a dated `.dump` atomically, and leaves no `.tmp` and no final file when `pg_dump` fails.
     - `restore-test.sh` fails on a count mismatch and on an empty table list.
     - Unit-file checks: the dump timer is daily with `Persistent=true`, the restore timer is `OnCalendar=quarterly`, and the backup and logrotate services have the `OnFailure=` alert.
     - `install.sh` installs everything with no `@...@` placeholders left in the rendered logrotate config.
     - `bash -n` passes on each script, and `logrotate -d` runs on the rendered stanza when logrotate is installed, skipped otherwise.
3. **Batch 3, T3: live run on luminosity, records, walkthrough and patch.**
   - Install and run:
     - Stream the `deploy/` tree to a temp dir on luminosity and run `install.sh`.
     - Check that `systemctl --user list-timers` lists both timers.
     - Start the backup service once and confirm a dump file and sidecar exist.
     - Run the restore test with the default sidecar basis and again with `--live`.
     - Start the restore-test service once to prove the Discord post.
     - Run `logrotate -d` on the rendered stanza.
   - Write `docs/ops-log.md` (counts and results only), `docs/walkthroughs/26-backups.md` and `docs/handoffs/2026-11-standards-inventory-backups.patch`. The patch is built in a fresh clone of the standards repo; the real standards repo is never edited.
   - Gates and identity scan:
     - `uv run pytest -q`
     - `uv run ruff check && uv run ruff format --check && uv run mypy`
     - `scripts/scan-identity` prints nothing.

## What each test proves

- Prune tests: the retention policy is exactly 14 daily and 8 weekly (AC3), and the deletion path cannot touch other files.
- Shell tests with stubs: the dump command line matches the spec, failed dumps leave nothing behind, and the restore script cannot report a pass on a mismatch or on nothing compared.
- Static unit tests: the timers, alert wiring and install output are as specified (AC1 and AC4 beyond the live check).
- Live checks: AC1, AC2 and AC4 on the real host.

## Implementation Notes

## Questions
