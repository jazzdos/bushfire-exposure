---
id: st-191c
title: Ship the off-site sync and confirm the first copy and a restore
type: chore
epic: st-074d
priority: P2
depends_on: [st-6e43]
discovered_from: st-6e43
touches: [docs/ops-log.md, docs/walkthroughs/65-offsite-shipped.md, tests/test_offsite_shipped_records.py]
exclusive: false
created: 2026-12-08
updated: 2026-12-08
parked_complexity: routine
---
# Ship the off-site sync and confirm the first copy and a restore

## Description

Story st-6e43 adds `fire-exposure offsite-sync`, the weekly user timer (Sundays 05:11 UTC), the backup key wiring in `.env.tpl` and `deploy/compose.yaml`, and the install step in `deploy/backup/install.sh`. `deploy/ship.sh` ships only main commits, so the luminosity part of st-6e43 (its acceptance criterion 4) moves here and runs after st-6e43 merges, as st-168e and st-34c7 did.

The restore check needs a credential that can read the backup bucket `jazzdos-fire-exposure-backup`. The backup uploader can only put and list (`infra/iam.tf`), so it cannot download the dump. No agent widens the policy or creates a key. Jarrod chooses the read path (see the parked question).

## Acceptance Criteria

- [ ] Before the ship, the field names `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` are confirmed to exist in the 1Password item `fire-exposure` in vault `luminosity`. Only the names are checked; no value is printed or saved.
- [ ] Main is shipped once with `deploy/ship.sh` after a clean `--dry-run`, inside 04:30Z to 15:00Z by the luminosity clock, with no Dagster run in progress. The stack is healthy afterwards, and the ops log records the preflight and post-ship readings.
- [ ] `deploy/backup/install.sh` runs from the new release, and `systemctl --user list-timers` on luminosity lists the offsite timer with its next Sunday 05:11 UTC tick.
- [ ] `offsite-sync --dry-run`, then one real run: the ops log records the object count, the dump key and the raw file count. A second real run uploads nothing.
- [ ] The restore comparison: the uploaded dump is downloaded with the read path Jarrod chose and restored into a scratch database (as `deploy/backup/restore-test.sh` does). The per-table row counts match the dump's `.counts` sidecar, and the ops log records the comparison. If Jarrod chooses not to restore from the bucket, the ops log says so and records the weaker check he chose instead.
- [ ] `docs/ops-log.md` gets a new section, `docs/walkthroughs/65-offsite-shipped.md` has the four walkthrough headings, a records test pins both, and `uv run pytest -q`, the lint gate, `scripts/scan-identity` and `scripts/scan-identity --history` all pass.

## Orchestrator context (2026-12-08, from the worker session)

- Reach luminosity with `ssh luminosity`. Never act from 01:50Z to 04:30Z or from 15:20Z to 16:10Z. Ship only from 04:30Z to 15:00Z, never with a Dagster run in progress, and never interrupt a run. Ops actions are one-shot: one ship and one first sync. Reviewers and fixers never repeat them.
- History was rewritten on 2026-12-08 (st-5344). The sha deployed now, b4332c4 before the rewrite, is 3ff0f785c0d2cbcd071b455a82fb1d1f7a608a57 on main. Release directories keep their old names. Rollback means repointing `current` to an existing release directory.
- No manual partition or site run, no hand upload to the site bucket, no CloudFront invalidation. No delete in the backup bucket.
- Never print, log or save the backup or site AWS keys, MAP_KEY, FIRE_EXPOSURE_DSN, POSTGRES_PASSWORD or any container environment. Tracked files never hold a 12-digit number, an IP, a home path, an email or an ssh username. No em dashes in prose.
- Write multi-line text with the Write tool or a quoted heredoc, never an unquoted heredoc.
- Board files under `stories/` are CLI-only. Agents do not commit; the orchestrator commits.

## Questions

- 2026-12-08T15:49:33.558Z: Restore check for the off-site copy: the backup uploader key can only put and list in the backup bucket, so it cannot download the dump for the restore comparison. Which read path should this story use? (A) The existing operator AWS profile fire-exposure-tf on lux (it applied H4), for a one-off download of the dump and its .counts file after a head-object check, then restore-test.sh on luminosity. No new key, no policy change. (B) You add a read-only restore user in infra/ and create its key by hand as a new human step, and the download uses that key. (C) No restore from the bucket: compare the bucket listing (object count and the dump size) with the local files, and record that no restore was done. This does not meet the story text. Recommended: A.
