---
id: st-191c
title: Ship the off-site sync and confirm the first copy and a restore
type: chore
epic: st-074d
priority: P2
depends_on: [st-6e43]
discovered_from: st-6e43
touches: [docs/ops-log.md, docs/runbooks/restore-offsite.md, docs/walkthroughs/82-offsite-shipped.md, tests/test_offsite_shipped_records.py, tests/test_runbooks.py]
exclusive: false
created: 2026-12-08
updated: 2026-12-17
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
- 2026-12-16T23:26:01.150Z: Resume scope, 2026-12-16 23:30Z. Jarrod renewed the AWS login (the working command is aws login --profile accu-tracker; fire-exposure-tf reads its credentials from that profile, and aws sts get-caller-identity --profile fire-exposure-tf now succeeds). Done and never repeated: batch A (ship of 28d39d3) and batch B's install, dry run and two syncs. Their scrubbed readings are in the worktree git dir, .git/worktrees/st-191c/st-191c-readings/ under the repository root (A-preflight-and-ship.md, B-install-and-sync.md). Remaining, inside 04:30Z to 15:00Z by the luminosity clock: (1) read-only bucket checks from lux with --profile fire-exposure-tf: object count under raw/firms_ and curated/pgdump/, and the size of curated/pgdump/2026-12-09.dump against the recorded 31930526 bytes. The weekly unit ran again on 2026-12-13 at 05:11Z with Result=success, so the bucket count is expected to be above 2858; record that run's journal line as evidence, and do not start the unit. (2) The restore comparison, option A, on the first-copy dump curated/pgdump/2026-12-09.dump and its .counts file: head-object, presigned download on luminosity through ssh stdin, sha256 against the value recorded in the B readings (the local dump may have rotated away), then the installed restore-test.sh on the downloaded copy, then cleanup of the download and confirmation that the scratch database is gone. (3) Records and gates. Walkthrough 65 is now taken by 65-postal-areas-geojson.md, so the walkthrough is docs/walkthroughs/82-offsite-shipped.md and the records test pins that name. The ops-log section goes after the current last section. Plans and records name the worktree as .worktrees/st-191c, never by its absolute path, and batch prompts contain no commit step.

## Implementation Plan

## Plan for st-191c (resume, 2026-12-16): bucket checks, restore comparison, records

Verified in `.worktrees/st-191c` (branch story/st-191c, HEAD d1c6aef): main already contains st-6e43 (offsite-sync, `deploy/systemd/fire-exposure-offsite.{service,timer}`, `deploy/backup/install.sh`, `.env.tpl` BACKUP_AWS_ pair). Done and never repeated: batch A (1Password field-name check, dry run, one ship of main 28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece at 04:37:47Z on 2026-12-09, healthy 04:38:42Z, no rollback) and batch B (install.sh, timer, dry run 2858 would upload, first real sync 2858 uploaded, second run through the systemd unit 0 uploaded and 2858 already present). Their scrubbed readings are in the worktree git dir, `.git/worktrees/st-191c/st-191c-readings/` under the repository root (A-preflight-and-ship.md, B-install-and-sync.md, plus ledger.json, plan.md, batches.json from the first run). The recorded dump is `curated/pgdump/2026-12-09.dump`, 31930526 bytes, `dump_sha256=ad5c39d36b2fa6884dba738b7fe2700b71139a36ea6a8eca65fcd7a01f37ca27`, with `2026-12-09.counts` (233 bytes).

No ship, install, dry run or sync is repeated. The only repo changes are three record files at the end.

Restore read path is option A (Jarrod, 2026-12-09, reconfirmed 2026-12-11 and 2026-12-16): AWS profile `fire-exposure-tf` on lux, read-only calls only (list-objects-v2, head-object, presign) against bucket `jazzdos-fire-exposure-backup`; the presigned URL goes to `curl -K -` on luminosity over ssh stdin and is never shown or saved. The profile works again (aws login --profile accu-tracker renewed it).

Batches run strictly in order, each one-shot where it touches luminosity:

1. **C1. Bucket checks and weekly-run evidence** (lux, plus read-only luminosity journal). Confirms the luminosity clock is inside 04:30Z to 15:00Z. Counts objects under `raw/firms_` and `curated/pgdump/` (expected above 2858 because the 2026-12-13 05:11Z weekly run added files), reads the size of `curated/pgdump/2026-12-09.dump` against 31930526, and records the 2026-12-13 unit journal lines and Result. Does not start the unit. Writes `C1-bucket-checks.md` in the readings dir.
2. **C2. Restore comparison** (AC5). head-object on the dump and sidecar, free-disk check, no Dagster run check, presigned download over ssh stdin, sha256 against the B recorded value (the local dump may have rotated), installed `restore-test.sh` on the downloaded copy (basis sidecar, DIFF 0), cleanup of the download and confirmation the scratch database is gone. Writes `C2-restore.md`.
3. **D. Records and gates** (AC6). Writes the `docs/ops-log.md` section `## 2026-12-17 Off-site sync shipped, first copy confirmed and restored` after the current last section, `docs/walkthroughs/82-offsite-shipped.md` (walkthrough 65 is taken by 65-postal-areas-geojson.md; 66 to 71 are reserved for M8), and `tests/test_offsite_shipped_records.py`, from the readings only. Runs the gates.

Tests: `tests/test_offsite_shipped_records.py` proves the ops-log heading occurs exactly once and after the heading `## 2026-12-08 Off-site sync added, not yet shipped`; the section carries the key facts (ship sha, `deploy/ship.sh`, `--dry-run`, `deploy/backup/install.sh`, `fire-exposure-offsite.timer`, `fire-exposure offsite-sync`, bucket name, `fire-exposure-tf`, `restore-test.sh`, sidecar, both BACKUP_AWS_ field names, dump key, no manual, `### Acceptance criteria`); the section and walkthrough are identity safe (no em dash, no 12-digit number outside a hex id, no IP other than 127.0.0.1, no home path, no `@`, no key patterns, no `X-Amz`, `Signature=` or `AKIA`); walkthrough 82 has the title `# 82 Offsite shipped` and exactly the four H2 headings and references the records. Gates: `uv run pytest -q tests/test_offsite_shipped_records.py`, then `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history`, then the full `uv run pytest -q` once under `~/Documents/standards/scripts/suite-lock.sh` (about 20 min, Colima and the test db up via `scripts/db-up`).

Failure handling: any failure in C1 or C2 stops with needsHumanInput and a scrubbed reading; nothing is retried blindly, no other credential is tried, and no ops step is repeated. Rollback of the ship is not in scope (the stack was healthy); if ever needed, repoint `~/projects/fire-exposure/current` to the release directory named b4332c46ee4caaab8a3b55cf758cd6ba1c0dc6e3 and restart `fire-exposure.service`.
