# 37 Off-site copy

## What changed

A weekly job now copies the newest `pg_dump` and every raw FIRMS file to the private versioned bucket `jazzdos-fire-exposure-backup`. The files and what each adds:

- `src/fire_exposure/offsite.py` holds `sync(client, bucket, paths)`. It lists the bucket once, works out which candidate files are missing and uploads those. The candidates are every file under the `firms_*` raw datasets, the newest nightly dump and its `.counts` sidecar. The key is the file's path relative to the data root. The store is injected, so the module holds no credentials.
- `src/fire_exposure/cli/offsite.py` adds `fire-exposure offsite-sync [--dry-run]`. It reads the key pair, bucket and region from four environment variables, never prints them, and exits 2 if one is missing.
- `.env.tpl` adds `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY`, the backup uploader fields that already sit in the 1Password item `fire-exposure` in vault `luminosity`.
- `deploy/compose.yaml` passes those two secrets to the `code` service, with the non-secret literals `FIRE_EXPOSURE_BACKUP_BUCKET` and `FIRE_EXPOSURE_BACKUP_REGION`.
- `deploy/systemd/fire-exposure-offsite.service` and `fire-exposure-offsite.timer` run the command through `docker compose -p fire-exposure exec -T code`. The timer fires `Sun *-*-* 05:11:00 UTC`. The service has `OnFailure=fire-exposure-alert@%n.service`.
- `deploy/backup/install.sh` installs and enables the new pair with the other backup units.
- `src/fire_exposure/s3.py` adds `upload_file` to `BotoStore`, which streams one file with `put_object`.
- `docs/ops-log.md` has the section `## 2026-12-08 Off-site sync added, not yet shipped`.
- `docs/handoffs/2026-12-standards-inventory-offsite.patch` is a `git format-patch` file for the standards repo. It updates the `fire-exposure` row in `inventory/projects.md` and adds a `CHANGELOG.md` entry. Jarrod applies it at merge; nothing in `~/Documents/standards` was changed.
- Tests: `tests/test_offsite.py`, `tests/test_offsite_records.py`, and additions to `tests/test_s3.py`, `tests/test_deploy_config.py` and `tests/test_backup_prune.py`.
- `docs/walkthroughs/37-offsite.md` is this note.

Every test uses a fake store. Nothing in this story touched the real bucket or luminosity.

## Why

- **Weekly, and only the irreplaceable tier.** The raw NRT files cannot be fetched again once FIRMS replaces them, and `mart.exposure_history` keeps what was reported on each day, which cannot be rebuilt from the later final data, so both are worth a copy off the machine. The dump carries the history. Everything else can be rebuilt from public sources. The dumps are nightly and the raw files are append-only, so a weekly copy loses at most a week of new files from a total loss of the machine.
- **Key equals relative path.** The key says where the file lived, so a restore needs no mapping table and the same file always maps to the same key.
- **Presence by key only.** A key already in the bucket is skipped without comparing contents. The raw files never change after landing, and the dump name carries its date, so the sync never overwrites a key it finds. It also needs no checksum read of the bucket. The cost is that the sync cannot notice a bad object under an existing key and would not upload over it.
- **No delete anywhere.** The sync has no delete call. Bucket versioning and the 90 day noncurrent lifecycle rule in `infra/s3.tf` handle retention. The local prune of old dumps therefore never removes anything from the bucket.
- **Put and list only.** The uploader policy in `infra/iam.tf` allows `s3:PutObject` and `s3:ListBucket`. A leaked key cannot read data or delete a key, but it can overwrite the current version of any key, because `s3:PutObject` on the bucket allows it. Versioning keeps the previous version, and the 90 day noncurrent rule then removes it for good, so an overwrite has to be found and recovered within 90 days. Because presence is checked by key only, the sync would not repair an overwritten object. Whether to add Object Lock or a longer noncurrent retention is an open question for Jarrod on the follow-up. The other cost is that this key cannot restore (see the questions).
- **Literals for the bucket and region.** The story text had `op://` references for these. They are literals in compose instead, as for the site, because a reference to a 1Password field that does not exist would make `op run` fail for the whole stack and for the Discord alert unit. The bucket name is already tracked in `infra/variables.tf`.
- **Split from the luminosity part.** `deploy/ship.sh` ships only commits on main, so the ship, the install of the units, the first sync, the object count and the restore comparison cannot happen before this story merges. A follow-up story does them. The records here claim no run results.

## How to check

Safe on lux. These touch no AWS and no remote host:

```
uv run pytest -q tests/test_offsite.py tests/test_offsite_records.py tests/test_s3.py tests/test_deploy_config.py
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the tests pass, and both scans print nothing.

`fire-exposure offsite-sync --dry-run` needs `BACKUP_AWS_ACCESS_KEY_ID`, `BACKUP_AWS_SECRET_ACCESS_KEY`, `FIRE_EXPOSURE_BACKUP_BUCKET` and `FIRE_EXPOSURE_BACKUP_REGION` in the environment, and it lists the bucket, so it is not run in this story. Without the four variables it exits 2 and names the missing ones.

What cannot be checked before merge: the timer on luminosity, the first sync and a restore from the bucket. The units are not installed until the follow-up ships main, and restoring needs a read credential that does not exist yet (the first question below). The ops-log section lists what the follow-up will record.

## Likely questions

- **Why not delete from the bucket?** A sync that deletes turns a local mistake into a remote loss. Without delete the bucket is an append-only record, and the 90 day noncurrent expiry bounds the cost of old versions.
- **Why check presence by key only, not by checksum?** The files it copies do not change once written, so in normal running a key match means the same content. It is an assumption, not a check: an overwrite of an existing key by a leaked or misused key would go unnoticed. A checksum would need a read of every object or a stored digest, and the uploader cannot read.
- **Why not widen the uploader to read?** A key that can read can also be used to pull the data out, and it lives on the machine that is being protected against loss. The restore needs a separate read credential used by hand. The options are in the ops-log section: the operator profile on lux for a one-off download, a read-only policy and key added as a new human step, or a weaker size check from a listing that does not meet the story. Jarrod picks one on the follow-up.
- **Why Sunday 05:11 UTC?** It is hours after the nightly dump timer (02:30) and the daily refresh, so the dump it picks up is the one from that night, and the odd minute keeps it off the other timers. Sunday gives a weekly cadence, and `Persistent=true` runs a missed copy after a reboot.
- **What happens if no dump exists?** The command still syncs the raw files, then exits 1 with `no dump found under curated/pgdump`. The `OnFailure` alert fires, so a missing dump is noticed rather than silent.
- **What if the upload fails halfway?** The next run lists the bucket again and uploads only the keys that are still missing, so it carries on from where it stopped.
- **Are the keys in the repo or the logs?** No. They live in the 1Password item `fire-exposure`, and the command scrubs them from any error text.
