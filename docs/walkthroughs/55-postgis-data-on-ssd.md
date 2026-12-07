# 55 PostGIS data on the SSD

## What changed

On luminosity, nothing tracked changed. The steps, all on 2026-12-05:

- `~/.config/fire-exposure/host.env` was written as `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg`.
- Main `60e7819609e765b03bb158c07dcd76fd96feb963` was shipped with `deploy/ship.sh`. This installed the st-1950 unit and compose file and recreated PostGIS on the old data.
- After a clean stop, `/srv/fire-exposure` (1000:1000, 0755) and `/srv/fire-exposure/pg` (999:1000, 0700) were created by one approved root container.
- The data was copied by one uid 999 container with no network and the source mounted read-only. The manifests and the sha256 lists of both trees were identical.
- host.env was set to `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure/pg`, and the stack was started.
- The old directory `/mnt/data/fire-exposure/pg` is kept untouched as the rollback copy.

In the repo: the entry in `docs/ops-log.md`, this file, and the new tests in `tests/test_deploy_config.py`.

No PostgreSQL setting, compose file, unit or script changed.

## Why

- **The disk.** st-7b54 measured fdatasync after one 8 kB write at a median of 133,474 us on the USB disk, against 411 us on the root SSD. The 2026-11-28 recovery spent 1101.66 s syncing the data directory. Jarrod approved the move on 2026-12-04.
- **The result.** The same test on `/srv/fire-exposure` gave a median of 422 us for fdatasync and 784 us for fsync after one write, within 8 percent of the st-7b54 root-volume control. A manual `CHECKPOINT` took 0.009 s in the log, against 1.653 s for the ship `CHECKPOINT` on the old disk the same morning. The CHECKPOINT figure is one reading, not a benchmark.
- **Clean stop, then copy.** The files of a running cluster are not consistent. `pg_basebackup` would need a second cluster. A stopped cluster copied byte for byte starts without recovery.
- **Copy, not move.** The old directory is the rollback copy.
- **One root container.** It ran `mkdir`, `chown` and `chmod` for the two directories and nothing else, because sudo needs a password. Jarrod approved this on 2026-12-05. A uid 999 container for the copy keeps file owners without root. This stood in for human step H7 on this path, as on 2026-11-22.
- **/srv.** It follows the `/srv/envhealth` precedent on the same host.
- **Path in untracked host config.** The value has no default (st-1950), so a missing file fails loudly rather than starting PostGIS on the stale copy.
- **Ship first.** The migrate step of `ship.sh` needs PostGIS running, and the switch needs the st-1950 unit to read host.env.
- **Directory sizes masked.** The manifest records no size for directories, because ext4 directory sizes reflect history and differ between copies.
- **pg_dump.** It still writes to `/mnt/data`, which is now a different disk from the live data. That is the better arrangement for backups.

## How to check

Read-only commands. Expected output is from 2026-12-05.

```
ssh luminosity 'cat ~/.config/fire-exposure/host.env'
```

Expected: `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure/pg`.

```
ssh luminosity 'findmnt -T /srv/fire-exposure/pg -o TARGET,SOURCE,FSTYPE'
ssh luminosity 'lsblk -s -o NAME,TYPE,ROTA /dev/mapper/ubuntu--vg-ubuntu--lv'
```

Expected: target `/`, source `/dev/mapper/ubuntu--vg-ubuntu--lv`, type `ext4`. In `lsblk`, every row has ROTA 0.

The mount source of the PostGIS container, found by compose labels as in walkthrough 53:

```
ssh luminosity "docker inspect --format '{{range .Mounts}}{{.Source}}=>{{.Destination}} {{end}}' \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis)"
```

Expected: `/srv/fire-exposure/pg=>/var/lib/postgresql/data` plus the `init.sql` mount from the release directory.

No recovery line in the PostGIS log:

```
ssh luminosity "docker logs \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) 2>&1 | grep -E 'automatic recovery|not properly shut down|redo starts|invalid record|database system was interrupted'"
```

Expected: no output. This holds until the next restart that is not clean.

Row counts, with the numbers from 2026-12-05 06:00Z (before the stop) and 06:03Z (after the start):

```
ssh luminosity '. ~/.local/lib/fire-exposure/backup/lib.sh; pg psql -U postgres -d exposure -Atc "select count(*) from core.hotspot"'
```

Expected on 2026-12-05: `core.hotspot` 394419, `ref.building` 778828, `ref.mesh_block` 43322, `mart.exposure_current` 40138, `mart.exposure_history` 87171. The counts grow after the next `daily_refresh` writes at 02:17Z.

The `pg_test_fsync` command shape, with the temporary directory on the new filesystem:

```
docker run --rm --network none --pull never --user 1000:1000 -v /srv/fire-exposure/fsync-test:/t \
  --entrypoint /usr/lib/postgresql/17/bin/pg_test_fsync <PostGIS image> -f /t/pg_test_fsync.tmp -s 5
```

Create `/srv/fire-exposure/fsync-test` first and remove it afterwards. Time rules, read from `date -u` on luminosity:

- Never between 01:50Z and 04:30Z, or between 15:20Z and 16:10Z.
- Never while a Dagster run is in progress.

Local gates:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Expected: pytest and the lint gate pass, and `scripts/scan-identity` prints nothing.

## Likely questions

**How do I roll back?**

- Since 2026-12-07 this rollback no longer exists: the old directory was removed (walkthrough 61, `docs/walkthroughs/61-old-pg-dir-removed.md`). Recovery is now from the nightly `pg_dump`.
- Set host.env to `FIRE_EXPOSURE_PG_DATA=/mnt/data/fire-exposure/pg`, then run `systemctl --user restart fire-exposure.service`.
- Any write since the move is lost on rollback unless the data is copied back first. To keep them: stop the stack cleanly, then run the same uid 999 copy in reverse, new tree to old.
- Never roll `current` back past st-1950. The older release hardcodes the old path.

**When can the old directory be removed?** After one successful `daily_refresh` (02:17Z) and one `pg_dump` (15:30Z) from the new location. Removal needs uid 999 or root, so it needs Jarrod's approval. It is not part of this story.

**What if host.env goes missing?** The unit does not start and the alert fires (st-1950). ship.sh also stops at step 1.

**Is there enough disk space?** The root filesystem had 247,873,970,176 bytes free (about 231 GiB), against 787,409,578 bytes of data in 2549 files.

**Are the backups affected?** No. `lib.sh` finds the container by compose labels, not by path.

**Were PostgreSQL settings changed?** No.

**What stays on /mnt/data?** The Dagster compute logs and artifacts, and the dumps. Dagster's run storage is in the `dagster` database, inside the moved directory.

**How many times was the stack stopped?** Twice: the ship restart, and the move.
