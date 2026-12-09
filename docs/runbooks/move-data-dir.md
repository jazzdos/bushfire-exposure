# Move the PostGIS data directory

## When to use

The PostGIS data directory must change path or disk. The path is set only in the untracked `~/.config/fire-exposure/host.env` on luminosity, as `FIRE_EXPOSURE_PG_DATA`. It has no default. The compose bind has `create_host_path: false`, the unit `fire-exposure.service` reads host.env with an `EnvironmentFile=` line that has no leading `-`, and `deploy/ship.sh` checks that the path is a directory. A wrong or missing path therefore fails the start and never starts an empty cluster ([ADR 0007](../decisions/0007-postgis-data-on-ssd-path-from-host-config.md)).

## Before you start

- Never act on luminosity from 01:50Z to 04:30Z (daily refresh) or from 15:20Z to 16:10Z (backup). Do risky work only from 04:30Z to 15:00Z. These rules are listed in [the architecture rules](../architecture.md#rules).
- Read the clock with `ssh luminosity 'date -u'`.
- No Dagster run may be in progress. Check the Dagster UI runs page over Tailscale for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING, as the ops-log preflights do. Never interrupt a run.
- The move stops the whole stack, so keep 90 minutes clear of the next schedule tick and clear of the next fire-exposure timer, as the 2026-12-05 preflight did.
- A move is a one-shot action: do it once, record it in `docs/ops-log.md` and do not repeat it. If a step fails, stop and report. Do not retry blindly.
- A release that includes st-1950 (host.env and the `FIRE_EXPOSURE_PG_DATA` mount) must already be running. See [ship](ship.md).
- A dump from the same day exists in `/mnt/data/fire-exposure/curated/pgdump`, `pg_restore --list` reads it, and the row counts of the main tables are written down before the stop.
- The target filesystem has room for the directory. It was 787 MB on 2026-12-05.
- Root is not available, because sudo needs a password. The 2026-12-05 move used one root container to create the new directory, and Jarrod approved it. Creating the new directory needs his approval again. PostgreSQL runs as uid 999, so the directory must be 999:1000 with mode 700 and its parent 1000:1000 with mode 755. The copy used a uid 999 container.

## Steps

The readings and the container constraints are in [PostGIS data directory moved to the root SSD](../ops-log.md#2026-12-05-postgis-data-directory-moved-to-the-root-ssd). The container commands are not repeated here. Copy their constraints, not their text.

1. Take the preflight readings: the clock, 0 runs in progress, the timers, the current host.env line, the free space on the target and the owner and mode of the old directory.
2. Stop the stack. A clean fast shutdown took about 3 s on 2026-12-05:

   ```
   ssh luminosity 'systemctl --user stop fire-exposure.service'
   ```

3. Create the new directory with the owner and mode above, using the approved root container.
4. Copy the tree with one uid 999 container that has no network (`--network none`) and mounts the source read-only. Then flush with `sync -f` on the target filesystem. The copy of 787 MB took 30 s.
5. Compare the two trees with uid 999 read-only containers: a manifest of every entry (directory sizes masked) and a sha256 list of every file. Both pairs must be identical.
6. Set `FIRE_EXPOSURE_PG_DATA` in `~/.config/fire-exposure/host.env` to the new path.
7. Start the stack:

   ```
   ssh luminosity 'systemctl --user start fire-exposure.service'
   ```

   On 2026-12-05 the downtime was 123.8 s from the start of the stop to PostGIS ready, about 134 s to PostGIS healthy and 140 to 145 s to code healthy.
8. Record the move in `docs/ops-log.md`.

## Check it worked

All commands are read-only. Replace `<new path>` with the new directory.

- The new path is on the intended filesystem:

  ```
  ssh luminosity 'findmnt -T <new path> -o TARGET,SOURCE,FSTYPE'
  ```

- The PostGIS mount source is the new path ([walkthrough 55](../walkthroughs/55-postgis-data-on-ssd.md)):

  ```
  ssh luminosity "docker inspect --format '{{range .Mounts}}{{.Source}}=>{{.Destination}} {{end}}' \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis)"
  ```

- The new PostGIS log has no recovery line (expect no output):

  ```
  ssh luminosity "docker logs \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) 2>&1 | grep -E 'automatic recovery|not properly shut down|redo starts|invalid record|database system was interrupted'"
  ```

- Row counts after the start equal the counts before the stop, for example:

  ```
  ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg psql -U postgres -d exposure -Atc "select count(*) from core.hotspot"'
  ```

- PostGIS and code report healthy, and `fire-exposure.service` is active with NRestarts 0.
- In the Dagster UI, the code location `fire_exposure` is LOADED, 0 runs are in progress, and the run counts and the schedule and sensor states are the same as before the move.

## Undo

Keep the old directory until one successful `daily_refresh` and one `pg_dump` have run from the new location and Jarrod approves the removal. Until then the rollback is to set `FIRE_EXPOSURE_PG_DATA` in host.env back to the old path and restart `fire-exposure.service`. Any write since the move is lost unless it is first copied back: stop the stack cleanly and run the same uid 999 copy in reverse ([the 2026-12-05 rollback](../ops-log.md#rollback-and-removal-of-the-old-directory)). Never roll `current` back past st-1950.

Removing the old directory is a separate step that needs approval. On 2026-12-07 it used a uid 999 container with no network that deleted the contents, then `rmdir` ([removal record](../ops-log.md#2026-12-07-old-postgis-data-directory-removed-from-the-usb-disk), [walkthrough 61](../walkthroughs/61-old-pg-dir-removed.md)).

After removal there is no old copy to return to. Recovery is from the nightly dump, see [Rollback and recovery](../ops-log.md#rollback-and-recovery) and [restore-local](restore-local.md).

## Last exercised

2026-12-07. The move is in [PostGIS data directory moved to the root SSD](../ops-log.md#2026-12-05-postgis-data-directory-moved-to-the-root-ssd) (2026-12-05) and the removal is in [Old PostGIS data directory removed from the USB disk](../ops-log.md#2026-12-07-old-postgis-data-directory-removed-from-the-usb-disk).
