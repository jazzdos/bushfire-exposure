# Restore from the off-site bucket

## When to use

The off-site copy shipped and was restored once. The sync was added on 2026-12-08 ([off-site sync added, not yet shipped](../ops-log.md#2026-12-08-off-site-sync-added-not-yet-shipped)), shipped and first copied on 2026-12-09, and a dump fetched from the bucket restored with `PASS` on 2026-12-17 ([the record](../ops-log.md#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored)). Use this runbook for a real loss of the local dumps, or to check the copy again.

Use it to download a dump from the backup bucket with the operator profile and restore it into a scratch database. The read path is option A, chosen by Jarrod on 2026-12-09 and recorded in [decision 0009](../decisions/0009-off-site-copy-scope-and-no-read-credential.md) and [Restore credential gap](../ops-log.md#restore-credential-gap). The backup uploader key can only put and list (`infra/iam.tf`), so the read uses the operator AWS profile `fire-exposure-tf` on lux, as a one-off, with no new key and no policy change.

The bucket is `jazzdos-fire-exposure-backup` in ap-southeast-2, private and versioned. The key is the file path relative to the data root, so the newest dump is `curated/pgdump/YYYY-MM-DD.dump` with `curated/pgdump/YYYY-MM-DD.counts` beside it (`src/fire_exposure/offsite.py`).

## Before you start

- Work from lux in an operator session.
- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z.
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer. These are rules of this repo, see [the architecture rules](../architecture.md#rules).
- Do it once, record the result in `docs/ops-log.md` and do not repeat it. If a step fails, stop and report. Do not retry blindly.
- A presigned URL is a credential. Never paste it into a file, a commit, a log or the ops-log. It goes to luminosity over ssh stdin, not as an argument, so it is not in a process list or shell history.
- `deploy/backup/install.sh` must have installed `~/.local/lib/fire-exposure/backup/restore-test.sh` (see [ship](ship.md)).

## Steps

1. List the keys, from lux:

   ```
   aws s3 ls s3://jazzdos-fire-exposure-backup/curated/pgdump/ --profile fire-exposure-tf
   ```

2. Create a scratch directory under `interim/`, which is safe to delete. Never use `curated/pgdump`, so the nightly prune and the off-site sync never see the download:

   ```
   ssh luminosity 'mkdir -p /mnt/data/fire-exposure/interim/restore-offsite'
   ```

3. Presign the dump with a short expiry and pipe the URL into ssh without echoing it. Repeat for the `.counts` file, so the sidecar sits next to the dump:

   ```
   aws s3 presign s3://jazzdos-fire-exposure-backup/curated/pgdump/<day>.dump --profile fire-exposure-tf --expires-in 900 | ssh luminosity 'read -r url && curl -fsS -o /mnt/data/fire-exposure/interim/restore-offsite/<day>.dump "$url"'
   aws s3 presign s3://jazzdos-fire-exposure-backup/curated/pgdump/<day>.counts --profile fire-exposure-tf --expires-in 900 | ssh luminosity 'read -r url && curl -fsS -o /mnt/data/fire-exposure/interim/restore-offsite/<day>.counts "$url"'
   ```

4. Restore into the scratch database `exposure_restore_test` and compare with the sidecar:

   ```
   ssh luminosity '~/.local/lib/fire-exposure/backup/restore-test.sh /mnt/data/fire-exposure/interim/restore-offsite/<day>.dump'
   ```

5. Delete the downloaded files:

   ```
   ssh luminosity 'rm -rf /mnt/data/fire-exposure/interim/restore-offsite'
   ```

## Check it worked

- The script ends with `restore-test: PASS dump <day>.dump, basis sidecar, <N> tables`.
- The scratch database is dropped. This query expects 0:

  ```
  ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -Atc "select count(*) from pg_database where datname = \$\$exposure_restore_test\$\$"'
  ```

- The download directory is gone: `ssh luminosity 'ls /mnt/data/fire-exposure/interim'` does not list `restore-offsite`.

## Undo

Delete the scratch download directory (step 5). The bucket is read-only in this procedure and the presigned URL expires by itself.

## Last exercised

2026-12-17. The restore of `curated/pgdump/2026-12-09.dump` is in [Off-site sync shipped, first copy confirmed and restored](../ops-log.md#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored). That run kept the download in a `mktemp`-style scratch directory under `/var/tmp` with mode 0700, not under `interim/` as steps 2 to 5 do. Both places are outside `curated/pgdump`.
