# Triage a Discord alert

## When to use

A message arrives in the Discord channel behind `DISCORD_WEBHOOK_URL`. Two independent paths post there, and the wording tells them apart.

- Dagster `run_failure_alert` sensor (`src/fire_exposure/orchestration/alerts.py`). One message per failed run of any job. It reads `Run failed: job <job>, partition <date or none>, steps <failed steps or run level>, run id <id>`, and carries no error text.
- systemd `fire-exposure-alert@.service`, started by `OnFailure=` of a failed unit. It reads `fire-exposure: <unit> failed on <host>; see journalctl --user -u <unit>`. These units set `OnFailure=`: `fire-exposure.service`, `fire-exposure-backup.service`, `fire-exposure-restore-test.service`, `fire-exposure-offsite.service` and `fire-exposure-logrotate.service`.

The restore-test script also posts its own summary line, `restore-test: PASS ...` or `restore-test: FAIL ...`, through `deploy/backup/discord-post.sh` when it runs with `--notify`.

The systemd path does not depend on the Dagster stack being up. Both paths need the webhook. If Discord is down, no alert is raised: the Dagster sensor advances its cursor even when the send fails ([walkthrough 22](../walkthroughs/22-alerts.md)). Silence is not proof of health. The architecture summary is in [alerts and publishing](../architecture.md#alerts-and-publishing). Kuma, which walkthrough 22 describes, was removed.

## Before you start

- Reading logs and the Dagster UI is read-only and can be done at any time outside the no-touch windows below. Anything that changes luminosity follows these rules, listed in [the architecture rules](../architecture.md#rules).
- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z.
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer.
- If a step fails, stop and report. Do not retry blindly. Do not restart the stack with a run in progress.
- The Dagster UI is reached over Tailscale. The LAN name `luminosity.local` does not reach it.

## Steps

### A Dagster run alert

1. Open the run in the Dagster UI by the run id in the message and find the failed step and its error.
2. Follow [failed-partition](failed-partition.md).

### A systemd unit alert

1. Read the unit state and its recent log. Use the unit name from the message:

   ```
   ssh luminosity 'systemctl --user status <unit>'
   ssh luminosity 'journalctl --user -u <unit> --no-pager | tail -50'
   ```

2. Then by unit.
   - `fire-exposure.service` (the stack). Check that it is running and that the containers are healthy:

     ```
     ssh luminosity 'systemctl --user is-active fire-exposure.service'
     ssh luminosity 'docker ps --filter label=com.docker.compose.project=fire-exposure --format "{{.Names}} {{.Image}} {{.Status}}"'
     ```

     The unit fails its start if `~/.config/fire-exposure/host.env` is missing or names a path that is not a directory, see [move-data-dir](move-data-dir.md). After a ship, see [ship](ship.md) and [rollback](rollback.md).
   - `fire-exposure-backup.service`. Read the output of `deploy/backup/backup.sh` in the journal, check the free space on the data root, and use [restore-local](restore-local.md) to test the newest dump.
   - `fire-exposure-restore-test.service`. A FAIL summary names the dump, the basis and the reasons. See [restore-local](restore-local.md).
   - `fire-exposure-offsite.service`. The unit runs `fire-exposure offsite-sync` in the code container with `docker compose exec`. The command exits 1 on a storage error or when no dump exists, and exits 2 when one of its four variables is missing. The 2026-12-08 ops-log section records that this unit had not been installed on luminosity then ([record](../ops-log.md#2026-12-08-off-site-sync-added-not-yet-shipped)).
   - `fire-exposure-logrotate.service`. Read the journal for the logrotate error.

3. Fix the cause. A change to code or units is a ship, see [ship](ship.md), with its own record in `docs/ops-log.md`.

## Check it worked

- The unit is active, or its next scheduled run succeeds. For a Dagster alert, the covering run is SUCCESS.
- No new alert arrives.

## Undo

Nothing to undo, because triage is read-only. A fix is a ship with its own record, see [ship](ship.md) and [rollback](rollback.md).

## Last exercised

not yet exercised
