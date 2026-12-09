# 0007 PostGIS data lives on the SSD, with its path read from untracked host config

Status: accepted, 2026-12-04.

## Context

PostGIS on luminosity first kept its data directory on the USB data volume
at `/mnt/data/fire-exposure/pg`. On 2026-12-04 `pg_test_fsync` measured that
volume at a median of 133,474 us for one 8 kB write followed by fdatasync
(range 43,320 to 549,330 us over three runs) and 892,002 us followed by fsync.
The root volume gave 411 us and 793 us. The
[research note](../research/2026-12-04-postgis-fsync-latency.md) and
[walkthrough 53](../walkthroughs/53-fsync-latency.md) record the method.

The latency partly explains the 24.441 s `CHECKPOINT` on 2026-12-02 and the
2026-11-28 crash recovery, which took 1101.66 s to sync 2555 files. Neither
verdict is settled: the measurement was taken two and six days after the
events, and the log does not itemise the time outside the write and sync
phases.

Jarrod approved moving the data directory to the root SSD on 2026-12-04.

## Decision

The PostGIS data directory is on the root SSD filesystem. It has been
`/srv/fire-exposure/pg` since 2026-12-05
([walkthrough 55](../walkthroughs/55-postgis-data-on-ssd.md),
[ops log](../ops-log.md#2026-12-05-postgis-data-directory-moved-to-the-root-ssd)).

The path is the value `FIRE_EXPOSURE_PG_DATA` in the untracked
`~/.config/fire-exposure/host.env` on luminosity
([walkthrough 58](../walkthroughs/58-postgis-data-path-config.md)).
systemd reads the file through `EnvironmentFile=` in
`deploy/systemd/fire-exposure.service`, with no leading dash, and
`deploy/ship.sh` sources it in step 1. `deploy/compose.yaml` has no default
for the value and mounts it with the long bind syntax and
`create_host_path: false`. A missing value or a missing directory therefore
fails loudly, instead of starting PostGIS on a stale copy or on an empty
cluster.

The dumps stay under `/mnt/data/fire-exposure/curated/pgdump`, on the other
disk.

## Consequences

- After the move, `pg_test_fsync` gave a median of 422 us for fdatasync and
  784 us for fsync. A manual `CHECKPOINT` took 0.009 s, against 1.653 s for
  the ship `CHECKPOINT` on the old disk the same morning. The `CHECKPOINT`
  figures are one reading each, not a benchmark.
- The old directory was removed on 2026-12-07, after eight successful
  `daily_refresh` runs from the new location and dumps on 2026-12-05 and
  2026-12-06 ([walkthrough 61](../walkthroughs/61-old-pg-dir-removed.md),
  [ops log](../ops-log.md#2026-12-07-old-postgis-data-directory-removed-from-the-usb-disk)).
  There is no rollback copy. Recovery is from the nightly `pg_dump`.
- The live data and the dumps are on different disks, so one disk failure
  does not take both.
- `deploy/ship.sh` refuses to run without the host env file, and the unit
  does not start without it.
- The file is not tracked. A restore or rebuild of the host must recreate
  `host.env` by hand, with the one line `FIRE_EXPOSURE_PG_DATA=` and the path.
- The size of the root disk is now the capacity limit for PostGIS. On
  2026-12-05 the root filesystem had 247,873,970,176 bytes free, against
  787,409,578 bytes of data (walkthrough 55).
