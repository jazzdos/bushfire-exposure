# PostGIS fsync latency on luminosity

## Question and result

st-f0bf found that a PostgreSQL checkpoint and a shutdown on luminosity can take far longer than their write and sync phases account for, and that the 2026-11-28 crash recovery took about 19 minutes. This note asks whether the fsync latency of the disk under the PostGIS data directory explains those two events.

On 2026-12-04 `pg_test_fsync` measured the data volume at a median of 133,474 us for one 8 kB write followed by fdatasync (range 43,320 to 549,330 us over three runs) and 892,002 us followed by fsync (range 218,548 to 2,179,758 us), against 411 us and 793 us on the root volume, about 325 and 1,125 times slower. Verdicts: the latency partly explains the 24.441 s `CHECKPOINT` on 2026-12-02 (24.141 s of it lies outside the write and sync phases the log reports), and partly explains the 2026-11-28 crash recovery (1101.66 s to sync the data directory, 0.431 s per file over 2555 files). Neither is settled, because the measurement was taken two and six days later and the log does not itemise the time outside the write and sync phases.

## Checkpoint log summary

Coverage runs from 2026-11-28 05:11:05Z, the first line of the saved copy of the old PostGIS container log, to 2026-12-04 02:59:40Z, the last line read from the new container on the reading date (luminosity clock 2026-12-04 03:00Z). The PostGIS container was recreated on 2026-12-02 at 06:58Z: the old container's last line is 06:58:44Z and the new container's first line is 06:58:52Z. Nothing earlier than 2026-11-28 05:11:05Z survives in any log copy, so checkpoints before that date are not in the evidence.

The old container log exists as two saved copies, a full copy ending 2026-12-02 06:54:43Z and a ship-time tail starting 06:58:07Z. They do not overlap, and the 204 s between them is in neither copy. The 5-minute timed checkpoint cadence shows no hole there. The new container log is about 190 KB against a 10 MB per-file limit, so nothing has rotated away and it is complete from container start.

1698 checkpoints completed in the period (1170 old, 528 new): 1695 timed, and 3 forced (end-of-recovery, `CHECKPOINT` command, shutdown), all 3 in the old period. One shutdown checkpoint, started 2026-11-28 05:11:48Z, never completed and is excluded. "Unaccounted" is total minus write minus sync, that is time the log does not attribute to either phase. Seconds.

| Group | n | Write median | Write max | Sync median | Sync max | Total median | Total max | Unaccounted median | Unaccounted max |
|---|---|---|---|---|---|---|---|---|---|
| Whole period | 1698 | 4.692 | 269.734 | 0.234 | 135.574 | 5.783 | 341.639 | 0.487 | 183.695 |
| Old container | 1170 | 4.978 | 269.734 | 0.645 | 135.574 | 7.96 | 341.639 | 1.338 | 183.695 |
| New container | 528 | 4.354 | 269.345 | 0.077 | 43.676 | 4.925 | 270.858 | 0.157 | 56.238 |

A write maximum near 270 s with a small sync and unaccounted value is a checkpoint whose write phase is spread across most of the 5-minute interval, not a stall. The stall signal is in the sync and unaccounted columns. The largest unaccounted value, 183.695 s, is the checkpoint completed at 2026-11-30 22:42:59Z (write 145.56 s, sync 2.434 s, total 331.689 s).

The three events named in st-f0bf, with the fields as logged:

| Event | Complete at | Buffers | Write s | Sync s | Total s | Unaccounted s | Sync files | Longest sync s |
|---|---|---|---|---|---|---|---|---|
| Timed checkpoint | 2026-12-02 06:54:43Z | 42 | 21.763 | 15.261 | 66.047 | 29.023 | 18 | 2.756 |
| `CHECKPOINT` command (reason `immediate force wait`) | 2026-12-02 06:58:32Z | 41 | 0.115 | 0.185 | 24.441 | 24.141 | 20 | 0.044 |
| Shutdown checkpoint (reason `shutdown immediate`) | 2026-12-02 06:58:44Z | 14 | 0.547 | 2.218 | 7.880 | 5.115 | 12 | 1.075 |

Per-day medians show a pattern. The median total was 10.461 s on 2026-11-28 (from 05:11Z), 17.616 s on 2026-11-29 and 12.13 s on 2026-11-30, then 4.856, 5.2, 4.78 and 4.849 s on 2026-12-01 to 2026-12-04 (to 02:59Z). The daily median sync was 0.962, 3.445 and 1.551 s on the first three days and 0.072 to 0.331 s after. Medians hide short bad spells. Counting checkpoints whose sync or unaccounted time exceeded 30 s, the days were 5, 17, 24, 12 and 4 on 2026-11-28 to 2026-12-02, and 0 on 2026-12-03 and 2026-12-04. The new container had one continuous slow spell, 15 checkpoints from 2026-12-02 09:05:27Z to 10:14:26Z, with sync 6.625 to 43.676 s. The three events above fall inside a slower spell of the old and new containers that ran from 06:54Z to 07:04Z, so they are not a quiet baseline.

### Method

The checkpoint figures come from the log lines `checkpoint complete: wrote N buffers ...; write=W s, sync=S s, total=T s`. The inputs were three files saved from luminosity without a timestamp prefix: the two old-container copies (the full copy and the ship-time tail) and the new container's log. Rules:

- Unaccounted time is `total - write - sync`, rounded to 3 decimals.
- Medians are `statistics.median`. The 90th percentile is `statistics.quantiles(values, n=10, method="inclusive")[8]`, which interpolates linearly; the exclusive method gives 12.52 s, and 12.5 s either way.
- A checkpoint is slow when its sync time or its unaccounted time is over 5 s, and very slow when either is over 30 s. The "over 30 s" per-day counts use the very slow rule, dated by the completion time.
- Spells: only slow checkpoints (over 5 s) are grouped. A slow checkpoint joins the previous spell when its completion is at most 10 minutes (600 s) after the previous slow checkpoint's completion, and otherwise starts a new spell. A spell with fewer than 4 checkpoints is not listed in this note.
- The two old copies have no duplicate lines (see above), so the script does not de-duplicate them.
- Days are UTC dates of the `checkpoint complete` line. The shutdown checkpoint that never completed has no complete line and is not in the counts.

The script below applies these rules. Run as `python3 -I ckpt_summary.py old-full.log old-follow.log new-postgis.log`. On the saved logs it printed 1698 completed checkpoints, the medians and maxima in the table above, a 90th percentile of 12.5 s, the per-day counts 5, 17, 24, 12 and 4, and a 15-checkpoint spell from 2026-12-02 09:05:27Z to 10:14:26Z. It also lists the shorter spells.

```python
"""Summarise PostgreSQL checkpoint lines from saved container logs.

Usage: python3 -I ckpt_summary.py old-full.log old-follow.log new-postgis.log
The first two files are the old container's log copies, the third is the new
container's log. Inputs are read only.
"""

import re
import statistics
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

LINE = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) UTC \[(\d+)\] \w+:\s+(.*)$"
)
DONE = re.compile(
    r"checkpoint complete: wrote (\d+) buffers .*?write=([\d.]+) s, sync=([\d.]+) s, total=([\d.]+) s"
)
SLOW_LOW, SLOW_HIGH, SPELL_GAP_S = 5.0, 30.0, 600


def completions(path: str, period: str) -> list[dict]:
    rows = []
    for text in Path(path).read_text(errors="replace").splitlines():
        m = LINE.match(text)
        d = DONE.match(m.group(3)) if m else None
        if d:
            write, sync, total = (float(x) for x in d.groups()[1:])
            rows.append(
                {
                    "end": datetime.fromisoformat(m.group(1)),
                    "period": period,
                    "write": write,
                    "sync": sync,
                    "total": total,
                    "unaccounted": round(total - write - sync, 3),
                }
            )
    return rows


def slow(row: dict, limit: float) -> bool:
    return row["sync"] > limit or row["unaccounted"] > limit


def spells(rows: list[dict]) -> list[list[dict]]:
    out: list[list[dict]] = []
    for row in (r for r in rows if slow(r, SLOW_LOW)):
        if out and (row["end"] - out[-1][-1]["end"]).total_seconds() <= SPELL_GAP_S:
            out[-1].append(row)
        else:
            out.append([row])
    return out


old_full, old_follow, new = sys.argv[1:4]
rows = (
    completions(old_full, "old")
    + completions(old_follow, "old")
    + completions(new, "new")
)
rows.sort(key=lambda r: r["end"])
print("completed", len(rows))
for name in ("write", "sync", "total", "unaccounted"):
    values = [r[name] for r in rows]
    print(name, "median", round(statistics.median(values), 3), "max", max(values))
unaccounted = [r["unaccounted"] for r in rows]
print(
    "unaccounted p90",
    round(statistics.quantiles(unaccounted, n=10, method="inclusive")[8], 1),
)
print(
    "over 30 s per day",
    sorted(
        Counter(r["end"].date().isoformat() for r in rows if slow(r, SLOW_HIGH)).items()
    ),
)
for spell in spells(rows):
    if len(spell) >= 4:
        print("spell", spell[0]["end"], spell[-1]["end"], len(spell))
```

## pg_test_fsync

`pg_test_fsync` is not installed on the host. It was run from a throwaway container started from the PostGIS image (PostgreSQL 17.5), with no network, the host user's uid and gid, the `pg_test_fsync` binary as the entrypoint, `-s 5` and the default 8 kB write size. The test file was a new temporary file, `pg_test_fsync.tmp`, in a new directory under `/mnt/data` beside the PostgreSQL data directory: on the same ext4 filesystem as the data directory but outside it, so the running database and its files were not touched. The control used the same command with a new directory on the root volume (a different filesystem from `/mnt/data`, confirmed by `df`).

Shape of the command, run three times on the data volume and once on the root volume:

```
docker run --rm --network none --user <uid>:<gid> -v <new directory>:/t \
  --entrypoint /usr/lib/postgresql/17/bin/pg_test_fsync <PostGIS image> \
  -f /t/pg_test_fsync.tmp -s 5
```

Clock readings (the luminosity clock, `date -u`) on 2026-12-04: the gate check read 04:36:35Z, the directory was created at 04:36:50Z, run 1 ran 04:36:56Z to 04:38:37Z, run 2 04:39:07Z to 04:43:57Z, run 3 04:44:27Z to 04:48:05Z, the control 04:48:32Z to 04:49:52Z, and the removal was checked at 04:50:02Z. The measurement therefore started at 04:36:50Z and ended at 04:49:57Z. That is outside the 01:50Z to 04:30Z window and outside the `pg_dump` window of about 15:20Z to 16:10Z, in which disk writes from this story were not allowed. A Dagster check at 04:36:38Z (a GraphQL query for runs in STARTED, QUEUED, STARTING, NOT_STARTED or CANCELING) returned an empty list, so no Dagster run was in progress. The PostGIS container was up 46 hours and healthy before the measurement. Each test is nominally 5 s; the data-volume runs overran (run 1 took 1 min 41 s, run 2 4 min 50 s, run 3 3 min 38 s, the control 1 min 20 s) because single sync calls took seconds.

Results, microseconds per operation. `fsync_writethrough` is not available on this platform. Ratio is the data-volume median divided by the control.

| Test | Run 1 | Run 2 | Run 3 | Median | Root-volume control | Ratio |
|---|---|---|---|---|---|---|
| fdatasync, one 8 kB write | 133,474 | 43,320 | 549,330 | 133,474 | 411 | 325 |
| fsync, one 8 kB write | 892,002 | 218,548 | 2,179,758 | 892,002 | 793 | 1,125 |
| open_datasync, one 8 kB write | 43,762 | 50,729 | 254,566 | 50,729 | 398 | 127 |
| fdatasync, two 8 kB writes | 1,067,351 | 32,923 | 2,735,770 | 1,067,351 | 443 | 2,409 |
| fsync, two 8 kB writes | 2,912,361 | 715,267 | 10,762,021 | 2,912,361 | 851 | 3,422 |

The three data-volume runs differ by more than an order of magnitude on most lines, so the median of three is a loose figure and the range describes the result better. Run 1 is the median run on all four fdatasync and fsync lines, and its output follows in full.

```
5 seconds per test
O_DIRECT supported on this platform for open_datasync and open_sync.

Compare file sync methods using one 8kB write:
(in "wal_sync_method" preference order, except fdatasync is Linux's default)
        open_datasync                        22.851 ops/sec   43762 usecs/op
        fdatasync                             7.492 ops/sec  133474 usecs/op
        fsync                                 1.121 ops/sec  892002 usecs/op
        fsync_writethrough                              n/a
        open_sync                             0.170 ops/sec  5889353 usecs/op

Compare file sync methods using two 8kB writes:
(in "wal_sync_method" preference order, except fdatasync is Linux's default)
        open_datasync                         0.477 ops/sec  2096961 usecs/op
        fdatasync                             0.937 ops/sec  1067351 usecs/op
        fsync                                 0.343 ops/sec  2912361 usecs/op
        fsync_writethrough                              n/a
        open_sync                             0.976 ops/sec  1025018 usecs/op

Compare open_sync with different write sizes:
(This is designed to compare the cost of writing 16kB in different write
open_sync sizes.)
         1 * 16kB open_sync write             0.966 ops/sec  1035729 usecs/op
         2 *  8kB open_sync writes            2.165 ops/sec  461936 usecs/op
         4 *  4kB open_sync writes            2.147 ops/sec  465782 usecs/op
         8 *  2kB open_sync writes            0.801 ops/sec  1247945 usecs/op
        16 *  1kB open_sync writes            0.517 ops/sec  1934806 usecs/op

Test if fsync on non-write file descriptor is honored:
(If the times are similar, fsync() can sync data written on a different
descriptor.)
        write, fsync, close                   1.918 ops/sec  521463 usecs/op
        write, close, fsync                   2.702 ops/sec  370148 usecs/op

Non-sync'ed 8kB writes:
        write                           1302320.274 ops/sec       1 usecs/op
```

Removal check at 04:50:02Z: `pg_test_fsync` removed its own file, the directory on the data volume and the control directory were both removed (a listing of each returned "No such file or directory"), no container from the test remained in `docker ps -a` (all used `--rm`), and the PostGIS container showed 0 restarts and was up and healthy. Nothing was written inside the PostgreSQL data directory.

## Device and filesystem

The PostGIS data directory is a bind mount of a directory on `/mnt/data` into the container. `/mnt/data` is `/dev/sdb1`, ext4, mounted `rw,noatime`, 7.3 TB with 5.2 TB used (73%). The ext4 options in effect are `data=ordered`, write barriers on, `commit=5` and `nodiscard`. The device `sdb` is a rotational disk (`rotational` is 1) attached over USB through a JMicron JMS578 SATA bridge, using the `uas` driver on a 5 Gbit/s link, and its write cache is reported as `write back`. The root volume is a separate SATA SSD (`sda`, not rotational).

The volume is shared. Containers for a torrent client, a media server and two library managers mount directories under `/mnt/data`, as do the Dagster services and the PostGIS container. SMART health data is not available: `smartctl` is installed but needs sudo and no password was available, and a JMS578 bridge may also need `-d sat`. The kernel log and `tune2fs` output also need privilege and were not read.

Load readings from `iostat -x` for `sdb` and from `/proc/pressure/io` (PSI, the share of time tasks stalled on I/O):

| Reading | Time (UTC) | w_await ms | Flush await ms | %util | PSI some avg300 |
|---|---|---|---|---|---|
| Average since boot | 2026-12-04 03:03 | 65.39 | 77.10 | 9.50 | 6.25 |
| 5 s sample | 2026-12-04 03:03 | 106.25 | 141.33 | 8.50 | 6.25 |
| 5 s sample | 2026-12-04 03:03 | 79.81 | 159.12 | 25.52 | 6.06 |
| Before run 1 | 2026-12-04 04:36 | 59.85 | 70.03 | 55.02 | 70.14 |
| After run 1 | 2026-12-04 04:38 | 127.69 | 120.51 | 80.72 | 71.01 |
| Before run 2 | 2026-12-04 04:39 | 3989.50 | 1576.50 | 61.58 | 71.89 |
| After run 2 | 2026-12-04 04:43 | 992.09 | 745.00 | 85.92 | 80.22 |
| Before run 3 | 2026-12-04 04:44 | 1025.77 | 817.80 | 55.98 | 79.97 |
| After run 3 | 2026-12-04 04:48 | 721.38 | 696.20 | 52.60 | 80.19 |
| After control | 2026-12-04 04:49 | 1860.20 | 1245.67 | 74.62 | 79.84 |

The disk was quiet-to-moderate at 03:03Z (PSI about 6%) and heavily loaded when the runs started (PSI about 70% with no Dagster run in progress). The source of the load at 04:36Z was not identified; no process-level check was made. The control run on the root volume does not touch `sdb`, yet the `sdb` readings around it match those around the data runs, so the load on the disk was not caused by the test. During the runs the 5 s samples show read await of 250 ms to 1.1 s and flush await of 430 ms to 1.6 s. The root volume read 0.5 to 15 ms flush await.

PostgreSQL settings, read with `show` and not changed: `fsync` on, `wal_sync_method` fdatasync, `synchronous_commit` on, `full_page_writes` on, `wal_level` replica, `recovery_init_sync_method` fsync, `checkpoint_timeout` 5min, `checkpoint_completion_target` 0.9, `shared_buffers` 512MB.

## Does fsync latency explain the two events

### The 24.441 s CHECKPOINT on 2026-12-02

Verdict: partly explains.

The `CHECKPOINT` command at 06:58:32Z logged write 0.115 s and sync 0.185 s for a total of 24.441 s, so 24.141 s (98.8%) lies outside the write and sync phases that PostgreSQL logs. The log does not say what that time was spent on. This note therefore treats it as time outside those two phases, not as a measured fsync figure.

Against the measured latency: one 8 kB write followed by fsync took 0.219 to 2.180 s on the data volume (median 0.892 s), and two writes followed by fsync took 0.715 to 10.762 s. At those figures 24.141 s is about 11 to 110 sequential fsync operations at the extremes of the single-write range, or about 27 at the median. fdatasync, the method PostgreSQL uses for WAL, took 0.043 to 0.549 s per operation. So latency of the size measured, with the contention present during the runs, is large enough to account for 24 s if a few tens of sync operations sit in that phase. The log does not show how many.

Against the other checkpoints: 56 of 1698 completed checkpoints (3.3%) had 24.141 s or more of unaccounted time, 51 in the old container period and 5 in the new one (all five on 2026-12-02 between 09:05Z and 09:40Z). The 90th percentile of unaccounted time is 12.5 s and the median is 0.487 s. The same spell holds a neighbouring 66.047 s checkpoint 3.8 minutes earlier with 29.023 s unaccounted and a sync phase of 15.261 s. So 24 s is not an outlier among the checkpoints taken while the disk was slow, and the sync phase of a neighbour reached 15 s in the same spell.

What the evidence does not show: the latency measurement was taken two days after the event, under higher load than the checkpoint log shows for 2026-12-03 and 2026-12-04 (no checkpoint over 5 s of sync or unaccounted time on either day, to 02:59Z), and no disk reading exists for 06:58Z on 2026-12-02. What would settle it: record `iostat -x` flush await and PSI during the next ship's `CHECKPOINT`, and trace the checkpointer's sync calls with `strace -T` during a `CHECKPOINT` in a slow spell, to see whether the unaccounted time is spent in fsync-class calls.

### The 2026-11-28 crash recovery of about 19 minutes

Verdict: partly explains.

The log shows `syncing data directory (fsync)` running for 1101.66 s (18 min 21.7 s), 99.1% of the 1111.8 s from the `shutdown was interrupted` line to ready. Redo took 0.61 s. The step is PostgreSQL's pass over every file of the data directory at the start of crash recovery (`recovery_init_sync_method` is `fsync`, the default). On 2026-12-04 at 03:01Z, with no Dagster run in progress, the data directory held 2555 regular files (2469 under `base/`, 11 in `pg_wal/`) and 31 directories, 847 MB. That is 0.431 s per file, or 2.32 files per second.

The file count on 2026-11-28 was not recorded, and the directory was about 530 MB then, so the count was probably lower and the true seconds per file higher than 0.431. Treat 0.431 s as a lower bound.

Against the measured latency: 2555 files at 0.219 to 2.180 s per fsync (the single-write range) is 558 to 5,570 s, median 2,279 s, and 1101.66 s lies inside that range. At the flush latency of 77 to 159 ms read at 03:03Z, a quiet moment, the same count gives about 197 to 406 s, well under the observed time. So per-operation latency of the size measured under load can account for the recovery time, and quiet-time latency cannot. The checkpoint log supports a slower disk on that day: the median sync was 0.962 s on 2026-11-28 and 0.07 to 0.10 s on 2026-12-01 to 2026-12-03.

Limits on that reading: the measurement was six days later and at different load. A pass over mostly clean files may cost less per file than the test's write followed by fsync, or more if the shutdown that was cut off left dirty pages. The evidence cannot say how much of the 0.431 s per file is device latency and how much is the kernel and filesystem work of opening and syncing 2555 files. What would settle it: on the next unplanned or planned restart, record the file count, `iostat -x` and PSI during the sync step, or time the same pass on a copy of the data directory on the same volume at a recorded load.

## Limits

- One host and one measurement session: three `pg_test_fsync` runs on the data volume and one on the root volume, from 04:36Z to 04:50Z on 2026-12-04. The runs differ by more than an order of magnitude, so only the range is reliable.
- The load during the runs was high (PSI some avg300 about 70% to 80%, flush await 70 ms to 1.6 s) and its source was not identified. The figures include that contention and say nothing about the disk when idle, other than the 03:03Z readings of 77 to 159 ms flush await.
- No SMART data, kernel log or `tune2fs` output, because they need sudo. A reset or link error on the USB bridge cannot be ruled out or in.
- Checkpoint coverage starts at 2026-11-28 05:11:05Z. The 204 s between the two old log copies is missing. The time outside the write and sync phases is not itemised in the log.
- The data directory file count is from 2026-12-04, not the day of the recovery.
- Nothing was changed. No setting, container or file in the data directory was altered, and nothing is recommended. Options for later stories, not made here: a different disk for the data directory, a different `recovery_init_sync_method`, or finding what else loads the shared volume.
