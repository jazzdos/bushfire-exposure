# Rotate an AWS access key or the FIRMS MAP_KEY

## When to use

This rotation has not been performed. The runbook is written from the code and the records only. Use it to replace one of the two uploader access keys or the FIRMS MAP_KEY, for example after a suspected leak or on a schedule Jarrod sets.

The secrets live in the 1Password item `fire-exposure` in the vault `luminosity`. `.env.tpl` maps its fields to variables of the same name:

- `FIRMS_MAP_KEY`, used by the `firms_raw` asset.
- `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY`, the site uploader (IAM user `fire-exposure-site-uploader` in `infra/iam.tf`), used by the `site` asset.
- `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY`, the backup uploader (IAM user `fire-exposure-backup-uploader`), used by `fire-exposure offsite-sync`.
- `POSTGRES_PASSWORD`, `DISCORD_WEBHOOK_URL` and `FIRE_EXPOSURE_BIND_ADDR` are in the same item and are not part of this procedure.

Terraform creates no access key. Both keys were created by hand at H4 ([H4 record](../ops-log.md#2026-12-06-h4-s3-and-cloudfront-applied)), so rotation is also by hand. The operator AWS profile `fire-exposure-tf` on lux is a separate credential and is not rotated here.

## Before you start

- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z. These rules are listed in [the architecture rules](../architecture.md#rules).
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer.
- A rotation is a one-shot action: do it once, record it in `docs/ops-log.md` and do not repeat it. If a step fails, stop and report. Do not retry blindly.
- Never write a key id or a secret into a tracked file, the ops-log, a commit, a message or a log. Name the 1Password fields only. The FIRMS MAP_KEY never appears in logs, files or commit text.
- Secrets reach the stack through `op run --env-file .env.tpl` with the service account token, which systemd loads as a credential. The code container gets all of them in its environment when compose creates it (`deploy/compose.yaml`), so a new value is picked up when the stack restarts. `docker compose exec`, which the off-site unit uses, does not read the values again. The alert unit and `deploy/backup/discord-post.sh` call `op run` each time they run.

## Steps

### AWS access key

Do the pair for one IAM user at a time.

1. With the operator profile `fire-exposure-tf`, create a second access key for the same IAM user. An IAM user can hold two keys, so the old key keeps working.
2. Write the new key id and secret into the two 1Password fields of that pair, and nothing else. For the site uploader these are `SITE_AWS_ACCESS_KEY_ID` and `SITE_AWS_SECRET_ACCESS_KEY`. For the backup uploader they are `BACKUP_AWS_ACCESS_KEY_ID` and `BACKUP_AWS_SECRET_ACCESS_KEY`.
3. Restart the stack so the code container reads the new values. This stops every service, so follow the rules above and do it with no run in progress:

   ```
   ssh luminosity 'systemctl --user restart fire-exposure.service'
   ```

4. Confirm one successful use of the new key.
   - Backup pair: a read-only dry run in the code container lists the bucket and uploads nothing.

     ```
     ssh luminosity 'docker exec fire-exposure-code-1 fire-exposure offsite-sync --dry-run'
     ```

     It exits 0 when it can list the bucket, and exits 1 on a storage error or when no dump exists. It exits 2 when a variable is missing.
   - Site pair: the next `site_job` run, requested by `site_after_daily` after the daily tick, is SUCCESS.
5. Deactivate the old key with the operator profile and wait for one more successful use. Then delete it. Do not delete it before step 4 succeeds.
6. Record the rotation in `docs/ops-log.md` without any key id.

### FIRMS MAP_KEY

1. Get a new MAP_KEY from the FIRMS site.
2. Store it in the field `FIRMS_MAP_KEY` of the 1Password item.
3. Restart the stack as in step 3 above.
4. Confirm that the next `firms_raw` step succeeds. It runs on the next `daily_refresh` tick at 02:17Z, so read the result in the Dagster UI after that tick, outside the no-touch windows. A rejected key shows as a failed `firms_raw` step, then follow [failed-partition](failed-partition.md).

## Check it worked

- A run that uses the new key succeeds: `firms_raw` for the MAP_KEY, the `site` step of a `site_job` run for the site pair, or the `offsite-sync` dry run for the backup pair.
- For an AWS key, the old key is deleted in IAM.
- `fire-exposure.service` is active, the code location `fire_exposure` is LOADED and no run is in FAILURE.

## Undo

Until the old AWS key is deleted, put the old value back in the 1Password fields and restart `fire-exposure.service`. For the MAP_KEY, put the old value back in `FIRMS_MAP_KEY` and restart, which works only while FIRMS still accepts the old key. After the old AWS key is deleted, rotate again with a new key.

## Last exercised

not yet exercised
