---
id: st-6e43
title: Copy dumps and raw FIRMS files off-site weekly
type: chore
epic: st-074d
priority: P2
depends_on: [st-0be7, st-59bd, st-bd54]
touches: [.env.tpl, deploy/backup/install.sh, deploy/compose.yaml, deploy/systemd/fire-exposure-offsite.service, deploy/systemd/fire-exposure-offsite.timer, docs/handoffs/2026-12-standards-inventory-offsite.patch, docs/ops-log.md, docs/walkthroughs/37-offsite.md, src/fire_exposure/cli/offsite.py, src/fire_exposure/offsite.py, src/fire_exposure/s3.py, tests/test_backup_prune.py, tests/test_deploy_config.py, tests/test_offsite.py, tests/test_offsite_records.py, tests/test_s3.py]
exclusive: false
created: 2026-11-20
updated: 2026-12-08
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

# Plan for st-6e43: copy dumps and raw FIRMS files off-site weekly

## Findings that shape the plan (checked in the worktree)

- Prerequisites are in: `src/fire_exposure/s3.py` (`BotoStore`, explicit credentials only, `list_etags`, `put_object` with bytes), `infra/iam.tf` (backup uploader has only `s3:PutObject` on the bucket objects and `s3:ListBucket`), `infra/s3.tf` (backup bucket `jazzdos-fire-exposure-backup`, versioned, AES256 default, lifecycle expires noncurrent versions after 90 days), `deploy/backup/` and the three backup timers from st-0be7, and `deploy/systemd/fire-exposure-alert@.service`.
- `docs/ops-log.md` (2026-12-06 H4 section) says `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` already exist as fields in the 1Password item `fire-exposure` (vault `luminosity`) and are "not wired into `.env.tpl` or the compose file yet". The site key pattern (st-bd54) is: `.env.tpl` op reference, compose `code` env entry `X: ${X}`, bucket and region as literals in compose (bucket names are tracked in `infra/variables.tf`), names that avoid the default AWS credential chain.
- Raw layout is `<data_root>/raw/<dataset>/<as_of>/<name>` plus `<name>.sha256` sidecars. FIRMS datasets are `firms_<source>_sp` and `firms_<source>_nrt` (`src/fire_exposure/sources/firms.py`, `cli/hotspots.py`). In-flight writes use `.<random>.tmp` files in the same directory (`landing.py`), which must be skipped. Dumps are `<data_root>/curated/pgdump/YYYY-MM-DD.dump` with optional `YYYY-MM-DD.counts` sidecars (`deploy/backup/backup.sh`).
- `Paths.from_env()` in `src/fire_exposure/config.py` gives the data root; inside the `code` container `FIRE_EXPOSURE_DATA_ROOT=/mnt/data/fire-exposure`.
- The CLI discovers `src/fire_exposure/cli/<name>.py` modules that define `register(app)` automatically.
- Existing tests that must change: `tests/test_deploy_config.py` (forbids `BACKUP_AWS` in compose and `.env.tpl`, pins `.env.tpl` to six references, `DUMMY_ENV`) and `tests/test_backup_prune.py` (pins the unit list and the exact `systemctl enable` line in `install.sh`).
- `docker compose ... exec` still interpolates the compose file, and `FIRE_EXPOSURE_BIND_ADDR` has a `:?` guard that is only satisfied under `op run`. So the offsite service must wrap the exec in `op run --env-file .env.tpl --` and set FIRE_EXPOSURE_RELEASE/UID/GID exactly like `deploy/systemd/fire-exposure.service`.
- The alert unit also runs `op run --env-file .env.tpl`. Any `op://` reference to a field that does not exist makes `op run` fail for the stack and the alerts. The two BACKUP key fields are recorded as existing; a bucket-name field is not. Decision: the bucket name and region are literals in compose (`FIRE_EXPOSURE_BACKUP_BUCKET`, `FIRE_EXPOSURE_BACKUP_REGION`), matching the site pattern, and only the two key references go into `.env.tpl`. This deviates from the story text ("references for the key and bucket name") to avoid a new 1Password field that nobody has created and that could break the stack and the alerts; say so in the walkthrough.

## Order of work: two stories, not one

Code, tests, deploy files and records land in this story and merge to main. The luminosity part (ship, unit install, first sync, object count, restore comparison) goes to a follow-up story that runs after the merge, as st-168e and st-34c7 did, because `deploy/ship.sh` ships only main commits. Consequence: acceptance criterion 4 (timer listed on luminosity, first-run object count and restore comparison in the ops-log) is not met by this story and moves to the follow-up. The orchestrator should get Jarrod's approval for that split, as was done for st-168e, and file the follow-up (outline at the end). The planner and the code batches make no luminosity contact.

## Steps

1. `src/fire_exposure/s3.py`: add `BotoStore.upload_file(bucket, key, path)` that streams the file with `put_object(Body=<open file>)`. Add no other change. Test in `tests/test_s3.py` with the existing `Stubber` fixture: one expected `put_object` with Bucket, Key and `ANY` body, and the stored bytes are the file bytes. This proves large files are not read into memory twice and that credentials handling is unchanged.
2. `src/fire_exposure/offsite.py` (new). Protocol `OffsiteStore` with `list_etags(bucket) -> dict[str, str]` and `upload_file(bucket, key, path)` only, so no delete method exists on the type. `plan(client, bucket, paths)` lists the bucket once, builds candidates, and returns what is missing. `sync(client, bucket, paths, *, dry_run=False)` uploads the missing ones (skips the puts when `dry_run`) and returns a result with the uploaded keys, the count already present and the dump key. Candidates: every regular, non-symlink file under `raw/firms_*/` whose name does not start with `.`, plus the newest `curated/pgdump/YYYY-MM-DD.dump` (newest by name) and its `.counts` sidecar if present. Keys are POSIX paths relative to the data root. Presence is by key only, so nothing is ever overwritten (multipart and single-part ETags are not comparable anyway). Order: raw files sorted, then the dump and sidecar. No dump found: raw files are still synced and the result carries `dump_key=None`.
3. `src/fire_exposure/cli/offsite.py` (new): `register(app)` adds `offsite-sync [--dry-run]`. Reads `BACKUP_AWS_ACCESS_KEY_ID`, `BACKUP_AWS_SECRET_ACCESS_KEY`, `FIRE_EXPOSURE_BACKUP_BUCKET`, `FIRE_EXPOSURE_BACKUP_REGION` from the environment, exit 2 naming the missing variable names (never values). A module-level `open_store(...)` factory (default `BotoStore`) is the test hook. Output: `uploaded <key>` or, in dry-run, `would upload <key>`, then a summary line. Exit 1 on a store, boto or OS error (message scrubbed of the key id and secret) and when no dump exists (after the raw sync). Exit 0 otherwise.
4. `tests/test_offsite.py` (new), with a fake store that records every call and an extra `delete_objects` that fails the test if called:
   - AC1: 3 local raw files, bucket holds 2, plus an old and a newest dump: `sync` uploads exactly the missing raw file and the newest dump, no older dump, and makes no delete call.
   - AC2: a second `sync` on the same fake uploads nothing.
   - AC3: `offsite-sync --dry-run` through `CliRunner` prints the would-upload keys and makes no `upload_file` call.
   - Also: keys are relative to the data root; `raw/abs_*` and `raw/osm_*`, `interim/`, `.tmp` files and symlinks are ignored; the `.counts` sidecar goes with the dump; no dump gives raw uploads plus exit 1; missing env gives exit 2 with variable names and no values; an exception containing the secret is scrubbed from output; `offsite-sync` appears in `fire-exposure --help`.
5. Deploy config. `.env.tpl`: add `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` as `op://luminosity/fire-exposure/<NAME>` and fix the header comment (eight fields). `deploy/compose.yaml`, `code` service only: the two secrets as `${NAME}`, plus literals `FIRE_EXPOSURE_BACKUP_BUCKET: jazzdos-fire-exposure-backup` and `FIRE_EXPOSURE_BACKUP_REGION: ap-southeast-2`, with a comment like the site one. `deploy/systemd/fire-exposure-offsite.service` (oneshot, `OnFailure=fire-exposure-alert@%n.service`, same WorkingDirectory, Environment, EnvironmentFile and LoadCredential as `fire-exposure.service`, ExecStart wraps `op run --env-file .env.tpl -- docker compose -p fire-exposure -f deploy/compose.yaml exec -T code fire-exposure offsite-sync`, `TimeoutStartSec=1h`). `deploy/systemd/fire-exposure-offsite.timer` (`OnCalendar=Sun *-*-* 05:11:00 UTC`, `Persistent=true`, `WantedBy=timers.target`). `deploy/backup/install.sh`: install both units and enable the offsite timer in the same `enable --now` call.
6. Update `tests/test_deploy_config.py` and `tests/test_backup_prune.py`: backup variables in `DUMMY_ENV`; `.env.tpl` has exactly eight references with the new names; `BACKUP_AWS` is allowed in `.env.tpl` and compose only as those exact names, and the default-chain names stay forbidden; the `code` service gets the two secrets as `${NAME}` and the two literals; postgis, dagster-webserver and dagster-daemon see no `BACKUP_AWS` or `FIRE_EXPOSURE_BACKUP`; the offsite service has OnFailure to the alert template, Type=oneshot, the compose exec command and the credential; the timer is `Sun *-*-* 05:11:00 UTC` and persistent; `install.sh` installs and enables the new units (UNITS list and the exact enable line in `test_backup_prune.py`).
7. Records. `docs/ops-log.md`: new section `## 2026-12-08 Off-site sync added, not yet shipped` stating what landed, the deviation on the bucket name, the split to a follow-up story, and the restore-credential gap below. No run results are claimed. `docs/walkthroughs/37-offsite.md` with exactly the four H2 headings. `docs/handoffs/2026-12-standards-inventory-offsite.patch`: a `git format-patch` made in a scratch clone of `~/Documents/standards`, touching `CHANGELOG.md` and `inventory/projects.md` (fire-exposure row names the private versioned bucket as the off-site copy, weekly Sunday 05:11 UTC user timer, uploader can put and list only, line 1 `updated: 2026-12-08`), with an apply-order paragraph like the site patch's. Checked with `git apply --check` in a second fresh clone in the scratchpad. `tests/test_offsite_records.py` checks the ops-log heading and content, the patch (files, trailer, bucket name), the walkthrough headings, and identity safety (no em dash, no 12-digit number, no IP).
8. Gates by the orchestrator at the end: `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history`.

## Needs human input (restore step, belongs to the follow-up)

The backup uploader policy has no `s3:GetObject`, so the story's "download that dump from the bucket and restore it into a scratch database" cannot use the uploader key. The policy must not be widened and no key may be created by an agent. Missing credential: any identity that can read objects in `jazzdos-fire-exposure-backup`. Options for Jarrod:
- A. Use the existing operator profile `fire-exposure-tf` in the AWS config on lux (it applied H4) for a one-off read-only download of the dump and its `.counts` file, after confirming with a head-object call that the profile can read that bucket. Then copy the two files to a scratch directory on luminosity and run `restore-test.sh <dump>` (it accepts a dump path and compares against the sidecar). No new key, no policy change.
- B. Jarrod adds a read-only policy for an operator or restore user in `infra/` and creates a key by hand (a new H step), then the download uses that key.
- C. Settle for a weaker check (bucket listing size and object count against the local file) and record that no restore from the bucket was done. This does not meet the story text.
Recommendation: A, with Jarrod approving the use of that profile for read access.

## Follow-up story outline (luminosity, after merge)

Confirm field names `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY` exist in the 1Password item (names only) before shipping, since `.env.tpl` now references them. Ship the merged sha with `deploy/ship.sh` in 04:30Z to 15:00Z with no Dagster run in progress and not in the 15:20Z to 16:10Z window. Run `deploy/backup/install.sh` from the release. `docker compose ... exec -T code fire-exposure offsite-sync --dry-run`, then a real run; record the object count and key list in the ops-log; `systemctl --user list-timers` shows the offsite timer; the restore comparison per option above; a second run uploads nothing. The first Sunday 05:11Z tick is outside the forbidden windows.

## Implementation Notes

- 2026-12-08T15:44:00.606Z: Incident 2026-12-08 15:41Z to 15:43Z: while binding the planner, an unquoted shell heredoc ran a backtick-quoted ssh command from the orchestrator note text. It opened an idle login shell on luminosity inside the 15:20Z to 16:10Z no-touch window. No command was sent; the shell was killed at 15:43Z, and lux has no ssh process left. No other action on luminosity.
- 2026-12-08T16:24:29.623Z: Lease heartbeat: st-6e43 work running in the orchestrator session.
- 2026-12-08T16:45:07.880Z: Build done (wf_56394cf6-950, batches A, B, C, reviews clean). Final verification: pytest 1533 passed, 1 skipped, 3 deselected; ruff check, ruff format --check and mypy clean. Committed cd789e4 on story/st-6e43. scripts/scan-history exit 0 (gitleaks, tree and history identity scans clean). No luminosity contact, no op or AWS calls. The ship, install, first sync and restore check are st-191c, parked on the restore read path.

## Questions
