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
updated: 2026-12-11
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
- 2026-12-09T04:49:10.912Z: The fire-exposure-tf AWS profile session on lux has expired, so the off-site restore check cannot continue. Please run 'aws login --profile fire-exposure-tf' on lux (or tell me another way to refresh it), then unpark st-191c. The ship to luminosity and both off-site syncs already succeeded on 2026-12-09 (2858 files now in the backup bucket per the second run); only the bucket count check, the restore comparison (option A) and the records remain, inside the 04:30Z to 15:00Z luminosity window.

## Implementation Notes

- 2026-12-09T00:00:44.077Z: Jarrod answered the parked question on 2026-12-09 at 00:00Z: option A. The restore download uses the existing operator AWS profile fire-exposure-tf on lux, as a one-off, after a head-object check. No new key and no policy change.
- 2026-12-09T00:40:54.483Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T01:20:54.715Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T02:00:54.963Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T02:40:56.036Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T03:21:06.733Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T04:01:07.962Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T04:41:09.918Z: Lease heartbeat: st-191c work running in the orchestrator session.
- 2026-12-09T04:49:10.572Z: Build run wf_d6943312-73d (2026-12-09) stopped in batch B. Done, never repeat: batch A shipped main 28d39d3 at 04:37:47Z (dry run 9 lines, ship exit 0, healthy 04:38:42Z, no rollback, 1Password BACKUP_AWS_ labels present); batch B ran install.sh from the new release (offsite timer next Sun 2026-12-13 05:11 UTC), the dry run (2858 would be uploaded), the first real sync and the second run through the systemd unit (2858 already present). Not done: B's read-only bucket checks (list-objects-v2 count, remote size of the newest dump, local 31930526 bytes), all of C (head-object, presign, download, sha256, restore-test) and D (records and gates), because the fire-exposure-tf profile session on lux expired ('Your session has expired. Please reauthenticate using aws login'). Readings A and B, ledger, plan and batches are copied to the worktree git dir: .git/worktrees/st-191c/st-191c-readings/. The resume must re-plan from B's remaining read-only checks onward and must not re-run the ship, install, dry run or syncs.
- 2026-12-09T13:51:46.570Z: Walkthrough number clash: st-3975 (another session, publish postal_areas.geojson) adds docs/walkthroughs/65-postal-areas-geojson.md. If st-3975 merges first, st-191c's records should use the next free walkthrough number below 66 or above 71 (66 to 71 are reserved for M8) and its record test should follow.
- 2026-12-11T02:28:22.368Z: Jarrod confirmed the recommended path on 2026-12-11 at 02:28Z: he renews the fire-exposure-tf session with aws login, then the story is unparked and resumes inside the 04:30Z to 15:00Z luminosity window. At 02:27Z the profile session was still expired, so the story stays parked until aws sts get-caller-identity succeeds. Remaining work is unchanged: bucket count and size check, restore comparison (option A), records. Completed ops are never repeated.

## Implementation Plan

## Plan for st-191c: ship the off-site sync, confirm the first copy and a restore

Nothing in the repo changes except three record files at the end. Everything else is one-shot ops on luminosity (and lux for the AWS read). Verified in the worktree: main is 28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece (st-6e43 merged); `src/fire_exposure/cli/offsite.py` registers `offsite-sync [--dry-run]` and prints `would upload <key>` / `uploaded <key>` lines plus `dry run: N would be uploaded, M already present` / `N uploaded, M already present`; keys are paths relative to the data root (raw FIRMS files under `raw/firms_*`, newest `curated/pgdump/YYYY-MM-DD.dump` plus its `.counts` if present); `deploy/systemd/fire-exposure-offsite.{service,timer}` (Sun 05:11 UTC) and `deploy/backup/install.sh` already install it; `.env.tpl` already has the BACKUP_AWS_ pair; `deploy/ship.sh` takes a 40-char sha and `--dry-run`; `deploy/backup/restore-test.sh [--live] [--notify] [DUMP]` reads the dump on stdin into scratch DB `exposure_restore_test` and compares counts with the `<dump minus .dump>.counts` sidecar. The AWS CLI profile `fire-exposure-tf` exists on lux. The scratch dir `<scratchpad>/st-191c/` exists but has no `readings/` yet. No helper for Dagster GraphQL exists in the scratchpad, so batch A writes its own read-only one.

Restore read path is option A (Jarrod, 2026-12-09): on lux, `aws s3api head-object` and `aws s3 presign --expires-in 900` with `--profile fire-exposure-tf`, URL handed to `curl -K -` on luminosity through ssh stdin. No new key, no policy change, no bucket delete.

Batches run strictly in order (one task each) because each depends on the previous ops step and each ops step is one-shot:

1. **A. Preflight and ship.** Window and run checks, 1Password field-label check (AC1), dry run, one ship of 28d39d3f..., health readings (AC2). Stop with needsHumanInput on any failure.
2. **B. Install, dry run, two syncs.** `deploy/backup/install.sh` from the new release, timer listing (AC3), dump-and-sidecar precheck, `offsite-sync --dry-run`, first real run, second real run through the systemd unit (AC4).
3. **C. Restore comparison.** head-object check, free-disk check, presigned download via stdin, sha256 compare, `restore-test.sh` on the downloaded copy, cleanup (AC5).
4. **D. Records and gates.** Write `docs/ops-log.md` section, `docs/walkthroughs/65-offsite-shipped.md`, `tests/test_offsite_shipped_records.py` from the readings only; run the gates (AC6).

Tests: `tests/test_offsite_shipped_records.py` proves the ops-log section exists exactly once after the history-rewrite and off-site-added sections, carries the key facts (ship sha, dry-run, install, timer, counts, dump key, second run uploads nothing, restore comparison, chosen read path A, acceptance criteria), is identity safe (no em dash, no 12-digit number, no IP other than 127.0.0.1, no home path, no `@`, no key patterns), and that walkthrough 65 has the title and exactly the four H2 headings and references the records. Full gates: `uv run pytest -q` (about 20 min, once, Colima and fire-exposure-testdb on lux), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history`.

Rollback (any batch, only if the ship went wrong): repoint `~/projects/fire-exposure/current` to the release directory named b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3 (old-name directory for the deployed main 3ff0f785c0d2cbcd071b455a82fb1d1f7a608a57), restart `fire-exposure.service`, record it, return needsHumanInput.
