# Roll back to an earlier release

## When to use

Only if the stack is unhealthy after a ship, as in [the architecture rules](../architecture.md#rules). Otherwise ship forward, see [ship](ship.md).

## Before you start

- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z.
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer.
- A rollback is a one-shot action: do it once, record the result in `docs/ops-log.md` and do not repeat it. If a step fails, stop and report. Do not retry blindly.
- Release directories under `~/projects/fire-exposure/releases/` and the images on luminosity keep their pre-rewrite sha names after the 2026-12-08 history rewrite. List them with `ssh luminosity 'ls -1t ~/projects/fire-exposure/releases'` and map a name to a main commit through the [old-to-new table](../ops-log.md#old-to-new-commit-ids). See also [releases on luminosity](../ops-log.md#releases-on-luminosity).
- Never roll back past st-1950. The release shipped as `60e7819609e765b03bb158c07dcd76fd96feb963` (post-rewrite `f9f13eec9a8ca31a0c866c7832297b7f22f10ce1`) is the oldest allowed. Older releases lack the `FIRE_EXPOSURE_PG_DATA` mount and host.env, and the old data directory no longer exists ([floor](../ops-log.md#rollback-and-removal-of-the-old-directory), [removal](../ops-log.md#rollback-and-recovery)).
- Migrations are forward-only. Compare the migration files of the target release with `meta.schema_migrations`, and stop if the database holds a migration the target lacks:

  ```
  ssh luminosity 'ls ~/projects/fire-exposure/releases/<dir>/src/fire_exposure/sql/migrations'
  ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -XAtc "select version, name from meta.schema_migrations order by version"'
  ```

## Steps

Neither path below has been exercised. The 2026-12-08 ops-log section says that repointing `current` alone does not reinstall the units, so the newer unit files stay installed after a repoint.

1. Pick the target directory name from the listing and confirm its image exists:

   ```
   ssh luminosity 'docker image inspect fire-exposure:<dir> >/dev/null && echo present'
   ```

2. Repoint `current` atomically, the same way `deploy/ship.sh` does:

   ```
   ssh luminosity 'cd ~/projects/fire-exposure && ln -sfn releases/<dir> current.new && mv -T current.new current'
   ```

3. Restart the unit. It reads `current` and derives `FIRE_EXPOSURE_RELEASE` from `basename "$(pwd -P)"` (see `deploy/systemd/fire-exposure.service`):

   ```
   ssh luminosity 'systemctl --user restart fire-exposure.service'
   ```

4. Alternative, recorded in the [2026-12-08 ops-log section](../ops-log.md#releases-on-luminosity) and [walkthrough 24b](../walkthroughs/24b-first-deploy.md): run `deploy/ship.sh <post-rewrite sha of the target>`. It builds a new release directory under the new id and also reinstalls the units. It needs the new id from the old-to-new table, and the target must be on main.

5. Record the rollback in `docs/ops-log.md`.

## Check it worked

The checks in [ship](ship.md#check-it-worked), against the older sha: `current`, the three images, health, `fire-exposure.service` active, migrations, the PostGIS log, and the Dagster code location, runs and schedule states.

## Undo

Repoint `current` back to the newer release directory and restart `fire-exposure.service`, or ship the newer commit forward with [ship](ship.md).

## Last exercised

not yet exercised
