---
id: st-6e43
title: Copy dumps and raw FIRMS files off-site weekly
type: chore
epic: st-074d
priority: P2
depends_on: [st-0be7, st-59bd, st-bd54]
touches: [src/fire_exposure/offsite.py, src/fire_exposure/cli/offsite.py, deploy/systemd/fire-exposure-offsite*, deploy/compose.yaml, .env.tpl, tests/test_offsite.py, docs/ops-log.md, docs/handoffs/2026-11-standards-inventory-offsite.patch, docs/walkthroughs/37-offsite.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 7 (Backups) and STANDARDS section 9: raw NRT files and `mart.exposure_history` are irreplaceable, so they need a copy off luminosity. S26 makes the local dumps; S32 creates the private backup bucket and a backup uploader that can put and list but not delete. Needs human step H4 (the backup uploader key in the `luminosity` vault).

- `src/fire_exposure/offsite.py`: `sync(client, bucket, paths)` lists the bucket once, then uploads the newest weekly dump from `curated/pgdump/` and every file under `raw/firms_*/` not already present, with keys equal to the paths relative to the data root. It never deletes; bucket versioning and lifecycle (S32) handle retention. Uses S33's S3 client.
- CLI `fire-exposure offsite-sync [--dry-run]` (module `cli/offsite.py`).
- `.env.tpl` gains `op://` references for the backup uploader key and bucket name; `deploy/compose.yaml` passes them to `code` only.
- A user timer, Sundays 05:11 UTC, runs `docker compose -p fire-exposure exec -T code fire-exposure offsite-sync`, with `OnFailure=` the S24a Discord unit.
- Once after the first sync, download that dump from the bucket, restore it into a scratch database (as S26 does) and record the per-table row-count comparison in the ops-log.
- Records: ops-log entry and a standards inventory patch (epic E0) naming the bucket as the off-site copy.

## Acceptance Criteria

- [ ] With a fake S3 client that already holds 2 of 3 local raw files, `sync` uploads exactly the missing raw file and the newest dump, and makes no delete call.
- [ ] A second `sync` against the same fake client uploads nothing.
- [ ] `fire-exposure offsite-sync --dry-run` prints the keys it would upload and makes no put call (test).
- [ ] On luminosity, `systemctl --user list-timers` lists the offsite timer, and the ops-log records the first run's object count and the restore comparison.
- [ ] `git apply --check` of the inventory patch against a fresh clone of the standards repo exits 0.
- [ ] `docs/walkthroughs/37-offsite.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
