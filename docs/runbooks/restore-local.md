# Restore from the local dump

Part A restores the newest local dump into a scratch database as a test. Part B is the disaster restore into the live database. No script exists for Part B, a person decides before running it, and it has not been run on luminosity. A local run on 2026-12-10 against the test database showed how `ref` is recreated, and a local run on 2026-12-11 (test case B4) showed that `fire-exposure ref load-osm --version-id` gives a building version the id the dump's mart refers to (see Part B). Neither run covered a dump that refers to two versions or luminosity.

## When to use

- Part A: after a quarterly run needs recording, after a backup change, or before trusting a dump.
- Part B: only if the live database is lost or unusable. A person decides before running it, because the steps come from a run against the local test database only (`tests/test_restore_live.py`, 2026-12-10) and have not been run on luminosity.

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

   Options: `--live` compares against live counts, an explicit dump path restores that dump, `--notify` posts the summary to Discord through the webhook, and `--prep-sql FILE` runs a SQL file in the scratch database before the restore. The quarterly timer unit uses `--notify`.

2. The script restores into the scratch database `exposure_restore_test` and always drops it on exit. It tolerates `pg_restore` errors that mention `ref` (4 on 2026-11-22: 1 view and 3 foreign keys; 6 since migration `7301_first_reported_latest_views`, which makes `mart.exposure_first_reported` and `mart.exposure_latest` read `ref.building_version`: 3 views and 3 foreign keys) and fails on any other error. It also compares an object inventory of constraints, views and sequences in `meta`, `core` and `mart` between the source database and the restored one. The 6 objects that depend on `ref` (the 3 foreign keys to `ref.building_version` and the views `mart.exposure_current`, `mart.exposure_first_reported` and `mart.exposure_latest`) are tolerated as missing only because the scratch database has no `ref` schema. Any other missing object fails the run, and so does any missing object when the scratch database has a `ref` schema.

   The inventory comes from the live source database (`exposure`, or `FIRE_EXPOSURE_RESTORE_SOURCE_DB`) even when row counts use the sidecar. A migration shipped after the dump was taken can therefore make a correct restore fail with a named missing object. Check the ops-log for a later migration before treating it as a bad dump.

   The inventory check is in the repo. It runs on luminosity only after `deploy/backup/install.sh` has run there, which installs `deploy/backup/inventory.sql` beside the script.

3. After a quarterly run, add one line to `docs/ops-log.md` ([walkthrough 26](../walkthroughs/26-backups.md)).

### Part B: disaster restore into the live database

Not run on luminosity. No script exists for it, and a person decides before running it. The route below is the one a local run on 2026-12-10 shows works: `tests/test_restore_live.py` restores a dump in the test PostGIS container (PostgreSQL 17 with PostGIS 3.5), in scratch databases made and dropped by the test. It never touched luminosity or the live database, and its module docstring is the record.

What the record shows, in the test database:

- A plain restore into an empty database (the step 3 command of the old outline, `pg_restore --no-owner --no-privileges`) leaves `ref` missing. `pg_restore` exits 1 with 6 errors, all mentioning `ref`, which `deploy/backup/restore-test.sh` tolerates. Missing are the `ref` schema, its 8 tables (`ref.abs_edition`, `ref.building`, one building partition, `ref.building_version`, `ref.geometry_repair`, `ref.mesh_block`, `ref.postal_area`, `ref.static_heat_source`) with their indexes and sequence, the views `ref.building_current`, `mart.exposure_current`, `mart.exposure_first_reported` and `mart.exposure_latest`, and the three foreign keys from `mart.exposure_computed`, `mart.exposure_history` and `mart.exposure_history_version` to `ref.building_version`.
- `fire-exposure migrate` after that restore recreates nothing. It prints `no migrations to apply`, because the restored `meta.schema_migrations` lists every migration as applied. `fire-exposure ref load-abs` and `fire-exposure ref load-osm` both fail in that database, because the `ref` tables do not exist.
- The same restore has no SRID 9473 in `spatial_ref_sys`, because the dump holds no `public` schema and migrate does not run `0001_base.sql` again. The restored data is intact, but a transform to 9473 fails.
- Running `fire-exposure migrate` and the `ref` loads before the restore, then `pg_restore --clean --if-exists`, gave a complete database. `pg_restore` exited 0 with empty stderr, the object inventory of `ref`, `meta`, `core` and `mart` equalled the source's, every table in `meta`, `core` and `mart` had the source's row count, and migrate had registered SRID 9473. `--clean --if-exists` drops and recreates only the objects in the dump (`meta`, `core` and `mart`), so the reloaded `ref` stays.
- The route fails quietly if `ref.building_version` does not hold the ids that `mart.exposure_computed` and `mart.exposure_history` refer to. With `ref` present but no building version loaded, or with a version loaded under a different id, `pg_restore` exits 1 with 3 errors and the 3 foreign keys are missing. Row counts are equal in both cases. The route above now sets the ids explicitly: `ref load-osm --version-id <id> --extract-date <date>` registers the landed file under the id the mart uses, and test case B4 in `tests/test_restore_live.py` shows that a restore after it keeps all three foreign keys (one version, id 2) and that a wrong `--version-id` loses them. The script still tolerates the 3 errors, but its inventory check now fails when `ref` is present and the 3 foreign keys are missing (reproduced with `--prep-sql` in `tests/test_restore_live.py`). For this route any `pg_restore` error is still a failure.

Steps:

1. Stop the stack cleanly: `ssh luminosity 'systemctl --user stop fire-exposure.service'`.
2. Start only what the restore needs, which is the PostGIS service of the compose project, using the compose command in `deploy/ship.sh`.
3. Get an empty `exposure` database that has the postgis extension. Which case applies decides the commands. None of them has been run on luminosity. The admin flags match `deploy/backup/restore-test.sh` (`-d postgres -v ON_ERROR_STOP=1`).

   - PostGIS started on a fresh data directory: `deploy/postgis/init.sql` has already created an empty `exposure` (and `dagster`). Do not run `CREATE DATABASE exposure`, which would fail on the existing database.
   - The old `exposure` database still exists (the unusable case): if it is readable, take the Undo `pg_dump` first, then drop it. `WITH (FORCE)` ends any open connection. This drops only `exposure`, not `dagster`:

     ```
     ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg psql -U postgres -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE exposure WITH (FORCE)" < /dev/null'
     ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg psql -U postgres -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE exposure" < /dev/null'
     ```

   In both cases, make sure the extension is there (the script's own command, with `IF NOT EXISTS` because the database may already have it, adapted for `exposure`):

   ```
   ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg psql -U postgres -d exposure -v ON_ERROR_STOP=1 -c "CREATE EXTENSION IF NOT EXISTS postgis" < /dev/null'
   ```

4. Run `fire-exposure migrate` in the code container against that database, the way `deploy/ship.sh` runs it (`--no-deps`, so PostGIS is not touched). This creates every schema, table and view, including `ref`, and registers SRID 9473.
5. Reload `ref` before the restore, in the code container. The building versions must get the ids the dump's mart tables refer to, and `ref.building_version.version_id` is a generated identity column, so the ids come from `--version-id` and not from load order. The live mart refers to two versions: `mart.exposure_computed` rows for 365 dates are on `building_version_id` 1 (the 2026-11-21 extract, [ops-log](../ops-log.md#2026-11-22-backfill-of-the-2020-21-wa-season-from-firms-sp)) and rows from 2026-12-04 are on 2 ([ops-log](../ops-log.md#2026-12-08-hotspots-conflict-fix-shipped-and-2026-12-04-loaded)).
   1. Run `fire-exposure ref load-abs`, after `fire-exposure ref fetch-abs` if the extract is not landed.
   2. Read the ids the mart refers to from the dump, without restoring it. `pg_restore --data-only` with a table filter writes the COPY data of those tables as text, and the third column of `mart.exposure_computed` and of `mart.exposure_history_version` is `building_version_id` (tested against a dump made in the test container, 2026-12-11). Run this with the dump named explicitly, as in step 7:

      ```
      ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg pg_restore --data-only --schema=mart --table=exposure_computed --table=exposure_history_version -f - < /mnt/data/fire-exposure/curated/pgdump/<day>.dump' | awk -F'\t' '/^\\\./{f=0} f{print $3} /^COPY mart\.(exposure_computed|exposure_history_version) /{f=1}' | sort -un
      ```

      It prints one id per line. If the output is empty or a column looks wrong (a migration may have changed the column order), restore the dump into a scratch database as in [Part A](#part-a-restore-test) and run `select distinct building_version_id from mart.exposure_computed` there instead.
   3. Find which landed file each id came from. The same technique reads the fetch log, which lists the `osm_buildings` landings in fetch order (the third column is `as_of`, the fifth is `path`):

      ```
      ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg pg_restore --data-only --schema=meta --table=fetch_log -f - < /mnt/data/fire-exposure/curated/pgdump/<day>.dump' | awk -F'\t' '/^\\\./{f=0} f&&$2=="osm_buildings"{print $3, $5} /^COPY meta\.fetch_log /{f=1}'
      ```

      Ids were assigned in fetch order when each file was registered, so the first landing is id 1 and the second is id 2 unless a fetch registered nothing. Confirm with the ops-log and with the earliest `utc_date` of each id in the mart, not by order alone. The `as_of` that this command prints, and the directory name under `raw/osm_buildings` (for example `20261121T212051Z`), is the extract's replication timestamp from the file header, not the fetch time. Its UTC date part (`YYYYMMDD`) is the value `fire-exposure ref fetch-osm` stored as `extract_date`, so pass that date as `--extract-date` in sub-step 4. The date in the file name can be one day later than the header date, so do not take it from the name. Cross-check it with `osmium fileinfo -g header.option.osmosis_replication_timestamp <file>` and the ops-log. The original landed files must exist under the raw data directory: a fresh `fire-exposure ref fetch-osm` gives a newer extract, not the old one.
   4. Load each version under its id, in any order, each with its own file and its extract date: `fire-exposure ref load-osm --pbf <landed file> --version-id <id> --extract-date <YYYY-MM-DD>`. Run it once per id. Each call registers the row in `ref.building_version` under the id given and loads its partition `ref.building_v<id>`. If the file is already registered under another id, or the id is used by another file, the command exits 1 and writes nothing, so stop and fix the arguments. Without `--version-id`, `ref load-osm` loads only the newest landed extract, and only if `ref fetch-osm` registered it.
   5. The registered row has `source_sha256` of 64 zeros, because the digest of the original download is not in the dump. It is the marker for a version restored this way. The identity sequence is moved to the highest id, so a later `fire-exposure ref fetch-osm` gets max(version_id) plus 1.
   6. Manual check before step 7: `select version_id, extract_date from ref.building_version order by 1` must list every id from sub-step 2 with the expected extract date. If an id is missing or wrong, stop and fix it before step 7. A wrong id costs the three foreign keys from the mart tables, and the restore itself still exits 1 with 3 errors and row counts equal, so nothing else shows it.

   Local record: test case B4 in `tests/test_restore_live.py` covers one version loaded under id 2 and the restore that follows. Two versions in one reload, and any run on luminosity, are not covered.
6. Save the inventory of the migrated database before the restore. After step 3 no live source exists, so this snapshot is the yardstick: the migrations create every constraint, view and sequence, and `ref` is loaded by step 5, so the snapshot has all six `ref`-dependent objects. It uses the installed `inventory.sql` (see [Part A](#part-a-restore-test)) and the same command as `restore-test.sh`, and writes on luminosity outside the dump directory:

   ```
   ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg psql -U postgres -d exposure -At -F " " -v ON_ERROR_STOP=1 -f - < ~/.local/lib/fire-exposure/backup/inventory.sql | LC_ALL=C sort > ~/inventory-before-restore.txt'
   ```

   The file must not be empty (`wc -l` on it).
7. Restore over the migrated database, dump named explicitly:

   ```
   ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg pg_restore --clean --if-exists --no-owner --no-privileges -U postgres -d exposure < /mnt/data/fire-exposure/curated/pgdump/<day>.dump'
   ```

   Expect exit 0 and no output. Any error means a missing object: stop and report. Do not tolerate `ref` errors here.
8. Rebuild the heat mask. The dump holds no `ref` rows, so `ref.static_heat_source` (60 cells on live, [ops-log](../ops-log.md#2026-11-23-static-heat-source-mask-built-and-mart-recomputed)) is empty after steps 4 to 7, and until it is rebuilt the next daily run and publish count hotspots inside masked sources such as Karratha. Run `fire-exposure ref build-heat-mask` in the code container. It reads `core.hotspot`, which the restore has just loaded, and prints the cells and checksum. The command starts its own `meta.run` row (kind manual) and writes its counts there, so that row is not a reference. Compare the output with the 60 cells and checksum in the 2026-11-23 ops-log entry linked above, and with the previous `static_heat_source` counts in the restored `meta.run`, which are the second newest row (`select counts->$$static_heat_source$$ from meta.run where counts ? $$static_heat_source$$ order by started_at desc offset 1 limit 1`). Hotspots loaded after the 2026-11-23 build can change the cells and checksum, and the previous run counts show whether the dump already held a different mask. The record does not cover this step.
9. Start the stack with `systemctl --user start fire-exposure.service`, after the checks below pass.

Still unknown, and not covered by the record: how long the `ref` reload takes and how large its downloads are on luminosity, whether `ref load-osm --version-id` works on luminosity and with two versions in one reload (B4 covers one version locally), what to do after a `pg_restore` that lost the foreign keys (re-running was not tried), restoring a dump older than the current migrations (the record used a dump taken from a database at the current migrations), and the loss of the `dagster` database (run history). Anything written after the dump is lost.

## Check it worked

- Part A: the final line reads `restore-test: PASS dump <name>, basis sidecar, <N> tables`, every table row is `OK`, the inventory line reads `restore-test: inventory <S> objects in source, 0 missing, 6 tolerated (depend on ref)`, and the scratch database is gone. This query expects 0:

  ```
  ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -Atc "select count(*) from pg_database where datname = \$\$exposure_restore_test\$\$"'
  ```

  A FAIL line: stop and report. Do not retry. A FAIL line whose reasons include `<M> objects missing from the restored database` has `  missing constraint ...` or `  missing view ...` lines above it, for example a lost foreign key from a mart table to `ref.building_version`.
- Part B, the checks the 2026-12-10 record used: `pg_restore` exited 0 with empty stderr, the object inventory of `ref`, `meta`, `core` and `mart` has every object of the source (in particular the 3 mart foreign keys, `mart.exposure_current` and `ref.building_current`; the inventory compares objects, not `ref` rows), the row count of every table in `meta`, `core` and `mart` equals the `.counts` sidecar of the dump, and SRID 9473 is in `spatial_ref_sys`. Row counts alone do not show a missing foreign key. After the stack starts, `fire-exposure.service` is active and the checks in [ship](ship.md#check-it-worked) hold. The query for `meta`, `core` and `mart` is `deploy/backup/inventory.sql`. After the restore, run the same command as step 6 with the output to `~/inventory-after-restore.txt`, then `ssh luminosity 'diff ~/inventory-before-restore.txt ~/inventory-after-restore.txt'`. Empty output means every object that the migrated database had survived the restore, and any `<` line is a missing object. The last column is `ref` in both, because `ref` is loaded before the restore, so compare it too. `INVENTORY_SQL` in `tests/test_restore_live.py` also covers `ref`. Two checks are not in the record and need a person: `ref.building_version` holds every id the mart refers to with the expected extract dates, and `ref.static_heat_source` has the cells and checksum of step 8, compared with the 2026-11-23 ops-log entry and the previous run counts, not with the run that step 7 itself creates. The `.counts` sidecar covers only `meta`, `core` and `mart`, so it shows neither.

## Undo

Part A leaves no state. Part B has no undo, so take a fresh `pg_dump` first if the live database is still readable, with the command `deploy/backup/backup.sh` uses (`pg_dump -Fc -n meta -n core -n mart -U postgres exposure`, written to a file outside the pgdump directory). Not run on luminosity. The drop in step 3 is not reversible without it.

## Last exercised

2026-12-17, see [Runbook checks exercised](../ops-log.md#2026-12-17-runbook-checks-exercised). That is the restore test of Part A on the newest local dump. The earlier record is [Nightly backups and restore test](../ops-log.md#2026-11-22-nightly-backups-and-restore-test). The disaster restore has not been run.
