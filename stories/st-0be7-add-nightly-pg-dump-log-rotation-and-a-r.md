---
id: st-0be7
title: "Add nightly pg_dump, log rotation and a restore test"
type: chore
epic: st-06c6
priority: P2
depends_on: [st-66d1]
touches: [deploy/systemd/fire-exposure-backup*, deploy/systemd/fire-exposure-restore-test*, deploy/backup/**, deploy/logrotate/**, docs/ops-log.md, docs/handoffs/2026-11-standards-inventory-backups.patch, tests/test_backup_prune.py, docs/walkthroughs/26-backups.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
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

## Implementation Notes

## Questions
