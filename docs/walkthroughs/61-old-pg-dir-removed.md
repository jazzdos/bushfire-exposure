# 61 Old PostGIS data directory removed

## What changed

On luminosity on 2026-12-07 the old PostGIS data directory `/mnt/data/fire-exposure/pg` was removed.

- One uid 999 container deleted its contents between 07:45:42.949Z and 07:45:47.454Z, exit 0.
- The ssh user then ran `rmdir /mnt/data/fire-exposure/pg` at 07:45:47.459Z, exit 0.
- Nothing else changed. There was no ship, restart or stop. host.env, compose, the units and the timers were not touched. Nothing else under `/mnt/data/fire-exposure` or `/srv/fire-exposure` was touched.

In the repo:

- the entry in `docs/ops-log.md` (2026-12-07 Old PostGIS data directory removed from the USB disk);
- this file;
- one line in `docs/walkthroughs/55-postgis-data-on-ssd.md`;
- `tests/test_old_pg_dir_records.py`.

## Why

- **The removal condition was met.** st-2bfd set it as one successful `daily_refresh` and one `pg_dump` from the new location. Eight `daily_refresh` runs succeeded after the move, and dumps were written on 2026-12-05 and 2026-12-06 (UTC). `pg_restore --list` read the newest: exit 0, 75 lines, 10 TABLE DATA entries. Jarrod approved the removal on 2026-12-07.
- **The stale copy was a risk.** A host.env pointed back at it would start PostGIS on data from 2026-12-05, and every write since the move would be lost from view. It also took 787,409,578 bytes on the USB disk.
- **Why uid 999 and not root.** The files belong to uid 999 under a mode 700 directory, so the owner can delete them without root. sudo on luminosity needs a password, and the root container approval was for st-2bfd only.
- **Why `find /old -mindepth 1 -delete` in a container with only that directory mounted.** The container cannot reach any other path. `--mount` refuses a missing source instead of creating it. There is no `rm -rf` on a host path.
- **Why rmdir by the ssh user.** The parent is 1000:1000 mode 755, and rmdir removes only an empty directory.
- **Why the time and run rules apply.** The nightly backup and the daily refresh need the disk and the stack undisturbed. The work ran at 07:45Z with 0 Dagster runs in progress, rechecked immediately before the delete.

## How to check

All commands are read-only. Expected output is from 2026-12-07.

The old path is gone:

```
ssh luminosity 'test -e /mnt/data/fire-exposure/pg; echo $?'
```

Expected `1`.

The parent has no `pg`:

```
ssh luminosity 'ls -A /mnt/data/fire-exposure'
```

Expected: curated, dagster, interim, raw.

host.env still names the new path:

```
ssh luminosity 'cat ~/.config/fire-exposure/host.env'
```

Expected `FIRE_EXPOSURE_PG_DATA=/srv/fire-exposure/pg`.

The mount source of the PostGIS container, found by compose labels:

```
ssh luminosity "docker inspect --format '{{range .Mounts}}{{.Source}}=>{{.Destination}} {{end}}' \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis)"
```

Expected: `/srv/fire-exposure/pg=>/var/lib/postgresql/data` plus the `init.sql` mount from the release directory.

The dumps:

```
ssh luminosity 'ls /mnt/data/fire-exposure/curated/pgdump'
```

Expected: dated dumps, the newest written after the move.

The removal command shape, already done and not to be rerun, with `<PostGIS image>` standing for the pinned image already on luminosity:

```
docker run --rm --network none --pull never --read-only --cap-drop ALL --security-opt no-new-privileges --user 999:999 --mount type=bind,source=/mnt/data/fire-exposure/pg,target=/old --entrypoint find <PostGIS image> /old -mindepth 1 -delete
rmdir /mnt/data/fire-exposure/pg
```

Time rules, read from `date -u` on luminosity: never act from 01:50Z to 04:30Z or from 15:20Z to 16:10Z, and never with a Dagster run in progress.

Local gates:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Expected: the tests and lint pass, and the scan prints nothing.

## Likely questions

- **Can I still roll back to the USB copy?** No. Recovery is from the nightly `pg_dump` in `/mnt/data/fire-exposure/curated/pgdump`. It covers the meta, core and mart schemas of the `exposure` database. `ref` is rebuilt from the OSM and ABS extracts, and the `dagster` run history is not in the dump.
- **What if host.env is pointed at the old path?** The start fails. The compose bind has `create_host_path: false` and `deploy/ship.sh` checks that the data path is a directory, so no empty cluster starts.
- **Why did free space change by the recorded amount?** `/mnt/data` free space rose from 2,146,017,521,664 to 2,146,805,428,224 bytes, 787,906,560 bytes. That is 496,982 bytes above the 787,409,578 bytes of file content, which fits directory blocks and block rounding. It was read once before and once after.
- **Was anything else under `/mnt/data/fire-exposure` touched?** No. The parent listing differs only by `pg`: curated, dagster, interim, raw remain.
- **Did the stack restart?** No. Uptimes continued at 25 hours and NRestarts stayed 0.
- **Was root used?** No. The delete ran as uid 999 and rmdir ran as the ssh user.
