# Ship a commit to luminosity

## When to use

A commit on main must run on luminosity. `deploy/ship.sh` ships only commits on main, given as a 40-character lowercase sha. It refuses a sha that is not a commit in this repository or not an ancestor of main (`git merge-base --is-ancestor <sha> main`).

## Before you start

These are rules of this repo, listed in [the architecture rules](../architecture.md#rules).

- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Ship only from 04:30Z to 15:00Z.
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Open the Dagster UI runs page over Tailscale and check that no run is in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer.
- A ship is a one-shot action: do it once, record the result in `docs/ops-log.md` and do not repeat it. If a step fails, stop and report. Do not retry blindly.
- `~/.config/fire-exposure/host.env` on luminosity must set `FIRE_EXPOSURE_PG_DATA` to an existing directory. Step 1 of the script checks this and fails before anything is built or stopped (see [walkthrough 58](../walkthroughs/58-postgis-data-path-config.md)).
- The data root `/mnt/data/fire-exposure` must exist and be writable (step H7).
- The restart stops and starts the whole stack. The 2026-12-04 ship read about 25 s of stack downtime ([ops-log](../ops-log.md#2026-12-04-verification-ships-for-the-postgis-clean-restart)), and the 2026-12-08 ship had all services healthy 45 s after the start ([ops-log](../ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded)).
- Release directories on luminosity created before the 2026-12-08 history rewrite keep their old sha names ([releases on luminosity](../ops-log.md#releases-on-luminosity)).

## Steps

1. Dry run first. It prints the remote commands and runs none. It exited 0 with 9 commands as of 2026-12-05.

   ```
   deploy/ship.sh --dry-run <sha>
   ```

2. Ship once.

   ```
   deploy/ship.sh <sha>
   ```

   The script runs these steps in order and stops at the first failure:

   1. Check host.env and `FIRE_EXPOSURE_PG_DATA`.
   2. Check the data root and create the Dagster and log directories.
   3. `git archive` the commit into `~/projects/fire-exposure/releases/<sha>`.
   4. Build the image `fire-exposure:<sha>` on luminosity.
   5. Run `fire-exposure migrate` with the new image (`--no-deps`, so PostGIS is not touched).
   6. Repoint `current` at the release.
   7. Install the two units, `fire-exposure.service` and `fire-exposure-alert@.service`, and run `daemon-reload`.
   8. Run CHECKPOINT on PostGIS.
   9. Restart `fire-exposure.service`.

   The script installs only those two units and enables nothing.

3. When timer units or backup scripts changed, install them with `deploy/backup/install.sh` from a checkout or release that contains `deploy/`. It copies the scripts to `~/.local/lib/fire-exposure/backup`, writes the logrotate config, installs the backup, restore-test, logrotate and off-site units and enables their four timers. It is safe to rerun and never touches the stack. The form recorded in [walkthrough 26](../walkthroughs/26-backups.md) runs it from this checkout:

   ```
   tar -C . -c deploy | ssh luminosity 'd=$(mktemp -d) && tar -x -C "$d" && bash "$d/deploy/backup/install.sh" && rm -rf "$d"'
   ```

4. Record the ship in `docs/ops-log.md`.

## Check it worked

All commands are read-only. Replace `<sha>` with the shipped sha.

- `current` points at the release, and the code, webserver and daemon images are `fire-exposure:<sha>`:

  ```
  ssh luminosity 'readlink ~/projects/fire-exposure/current'
  ssh luminosity 'docker ps --filter label=com.docker.compose.project=fire-exposure --format "{{.Names}} {{.Image}} {{.Status}}"'
  ```

  PostGIS and code report healthy.

- `fire-exposure.service` is active with NRestarts 0:

  ```
  ssh luminosity 'systemctl --user show fire-exposure.service -p ActiveState -p NRestarts'
  ```

- No migration is pending. The rows of `meta.schema_migrations` match the files in `src/fire_exposure/sql/migrations/` at the shipped commit:

  ```
  ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -XAtc "select version, name from meta.schema_migrations order by version"'
  ```

- No PostGIS recovery line in its log (expect no output), as in [walkthrough 55](../walkthroughs/55-postgis-data-on-ssd.md):

  ```
  ssh luminosity "docker logs \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) 2>&1 | grep -E 'automatic recovery|not properly shut down|redo starts|invalid record|database system was interrupted'"
  ```

- In the Dagster UI, the code location `fire_exposure` is LOADED, 0 runs are in progress, and the schedule and sensor states are the same as before the ship.
- After `deploy/backup/install.sh`, the timers are listed:

  ```
  ssh luminosity 'systemctl --user list-timers'
  ```

## Undo

See [rollback](rollback.md). Migrations are forward-only, so a schema change is not undone by a rollback.

## Last exercised

2026-12-17. The last real ship is in [Main shipped with migrations 7201 and 7301](../ops-log.md#2026-12-17-main-shipped-with-migrations-7201-and-7301): main `e128a01f261564246f744187a01ea89b57fe6da0` was shipped once on 2026-12-17 after a clean dry run, and `deploy/backup/install.sh` ran once from that release. The dry run of `deploy/ship.sh --dry-run <sha>` (exit 0, 9 lines) is also in [Runbook checks exercised](../ops-log.md#2026-12-17-runbook-checks-exercised). The earlier ship of 2026-12-09 is in [Off-site sync shipped, first copy confirmed and restored](../ops-log.md#2026-12-17-off-site-sync-shipped-first-copy-confirmed-and-restored).
