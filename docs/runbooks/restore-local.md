# Restore from the local dump

Part A restores the newest local dump into a scratch database as a test. Part B is the disaster restore into the live database. Part B has not been run, no script exists for it, and its `ref` step is unresolved.

## When to use

- Part A: after a quarterly run needs recording, after a backup change, or before trusting a dump.
- Part B: only if the live database is lost or unusable. A person decides before running it, because the steps are derived from the scripts and records and are untested.

## Before you start

- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z.
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- Keep 90 minutes clear of the next schedule tick, and clear of the next fire-exposure timer. These are rules of this repo, see [the architecture rules](../architecture.md#rules).
- If a step fails, stop and report. Do not retry blindly.
- Dumps are in `/mnt/data/fire-exposure/curated/pgdump`, named `YYYY-MM-DD.dump` by the luminosity local date. A `YYYY-MM-DD.counts` sidecar sits beside a dump when no writes landed during the dump.
- A dump holds the schemas meta, core and mart only. The `ref` schema and the `dagster` database are not in it.
- The script is `deploy/backup/restore-test.sh`. `deploy/backup/install.sh` installs it to `~/.local/lib/fire-exposure/backup` (see [ship](ship.md)).

## Steps

### Part A: restore test

1. Run the installed script. With no argument it takes the newest dump that has a sidecar and compares against the sidecar:

   ```
   ssh luminosity '~/.local/lib/fire-exposure/backup/restore-test.sh'
   ```

   Options: `--live` compares against live counts, an explicit dump path restores that dump, and `--notify` posts the summary to Discord through the webhook. The quarterly timer unit uses `--notify`.

2. The script restores into the scratch database `exposure_restore_test` and always drops it on exit. It tolerates `pg_restore` errors that mention `ref` (4 on 2026-11-22: 1 view and 3 foreign keys) and fails on any other error.

3. After a quarterly run, add one line to `docs/ops-log.md` ([walkthrough 26](../walkthroughs/26-backups.md)).

### Part B: disaster restore into the live database

Not yet run. The steps come from `deploy/backup/restore-test.sh` (`pg_restore --no-owner --no-privileges -U postgres -d <db>`, run inside the PostGIS container that `deploy/backup/lib.sh` finds by compose labels) and from [Rollback and recovery](../ops-log.md#rollback-and-recovery). Outline only, no flags beyond those in the script:

1. Stop the stack cleanly: `ssh luminosity 'systemctl --user stop fire-exposure.service'`.
2. Start only what the restore needs, which is the PostGIS service of the compose project, using the compose command in `deploy/ship.sh`.
3. Restore meta, core and mart into an empty `exposure` database that has the postgis extension, as the script does for its scratch database. Name the dump explicitly:

   ```
   ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg pg_restore --no-owner --no-privileges -U postgres -d exposure < /mnt/data/fire-exposure/curated/pgdump/<day>.dump'
   ```

   Expect the tolerated errors that mention `ref`.
4. Stop and decide before going on. The restored `meta.schema_migrations` records every migration as applied, so `fire-exposure migrate` skips them all. The dump holds no `ref` schema. `0001_base.sql` creates the `ref` schema and the migrations 1301, 1401, 1501 and 1601 create its tables and the `ref.building_current` view, so after step 3 none of them exists. `fire-exposure ref load-abs` and `fire-exposure ref load-osm` write into those tables and would fail. How to make `ref` exist is not recorded and is not settled by this runbook.
5. Once `ref` and its tables exist by a route the person has chosen, rebuild the data from the sources with `fire-exposure ref load-abs` and `fire-exposure ref load-osm` (the extracts are fetched by `fire-exposure ref fetch-abs` and `fire-exposure ref fetch-osm`), run in the code image. Load before the stack starts.
6. Run `fire-exposure migrate`, which applies any migration newer than the dump, then start the stack with `systemctl --user start fire-exposure.service`.
7. Compare row counts with the `.counts` sidecar of the dump.

What is lost: the `dagster` database (run history) and anything written after the dump. Open questions for the person deciding, none of which has been tested:

- How `ref` is created, because the migration records in the dump stop `fire-exposure migrate` doing it. Replaying the ref-creating migrations by hand is not safe to assume, since 1601 also creates mart objects that the dump already holds.
- Whether the view and the three foreign keys that fail during the restore (they refer to `ref`) can be recreated afterwards, and by what.

This whole of Part B is unverified.

## Check it worked

- Part A: the final line reads `restore-test: PASS dump <name>, basis sidecar, <N> tables`, every table row is `OK`, and the scratch database is gone. This query expects 0:

  ```
  ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -Atc "select count(*) from pg_database where datname = \$\$exposure_restore_test\$\$"'
  ```

  A FAIL line: stop and report. Do not retry.
- Part B: the row counts match the sidecar, `fire-exposure.service` is active, and the checks in [ship](ship.md#check-it-worked) hold.

## Undo

Part A leaves no state. Part B has no undo, so take a fresh `pg_dump` first if the live database is still readable.

## Last exercised

2026-11-22, see [Nightly backups and restore test](../ops-log.md#2026-11-22-nightly-backups-and-restore-test). That is the restore test of Part A. The disaster restore has not been run.
