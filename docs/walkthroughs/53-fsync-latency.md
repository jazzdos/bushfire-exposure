# 53 fsync latency on the PostGIS data volume

## What changed

- `docs/research/2026-12-04-postgis-fsync-latency.md`: a research note with the checkpoint log summary from 2026-11-28 05:11Z, the `pg_test_fsync` results on the data volume and a root-volume control, the device and filesystem readings, and a verdict on each of the two events found by st-f0bf.
- `docs/walkthroughs/53-fsync-latency.md`: this walkthrough.
- No code, test, PostgreSQL setting, compose file or host was changed. The measurement used a throwaway container and a temporary file outside the data directory, both removed.

## Why

- A slow fsync lengthens every ship's `CHECKPOINT` and shutdown, and any crash recovery. st-f0bf found a 24.441 s `CHECKPOINT` on 2026-12-02 (24.1 s of it outside the write and sync phases the log reports) and a crash recovery of about 19 minutes on 2026-11-28. This story measures whether the disk explains them.
- Headline: on the data volume (a rotational USB disk shared with media services) one 8 kB write followed by fdatasync took a median of 133,474 us over three runs (range 43,320 to 549,330 us) and followed by fsync 892,002 us (range 218,548 to 2,179,758 us). The root volume took 411 us and 793 us.
- Verdicts: the latency partly explains the 24.441 s `CHECKPOINT` and partly explains the recovery (1101.66 s to sync 2555 files, 0.431 s per file). Neither is settled, because the measurement came later and the log does not itemise the time outside the write and sync phases. The note says what would settle each.
- Log coverage is 2026-11-28 05:11:05Z to 2026-12-04 02:59:40Z, with a container recreate at 2026-12-02 06:58Z. Nothing earlier survives.

## How to check

Local gates, with Colima running and `scripts/db-up` run:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

`scripts/scan-identity` prints only the 8 baseline lines, all in board files under `stories/`. This story adds none, and the output is byte-identical before and after.

Read-only commands on luminosity to reproduce the log summary (nothing is written or restarted). The ssh session starts outside the compose project directory, so name the project with `-p`. PostgreSQL logs to stderr, so `2>&1` is required: without it the count is 0.

```
ssh luminosity 'cat <logs directory>/old-postgis-20261202-full.log <logs directory>/old-postgis-20261202-follow.log | grep -c "checkpoint complete"'
ssh luminosity 'docker compose -p fire-exposure logs postgis 2>&1 | grep -c "checkpoint complete"'
ssh luminosity "docker exec \$(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) sh -c 'find /var/lib/postgresql/data -type f | wc -l'"
```

The first counts completed checkpoints in the two saved copies of the old PostGIS container log in the logs directory on luminosity; expect 1170. The second counts them in the new container's log; expect 528 for the log up to 2026-12-04 02:59:40Z in the note, and more now, about 12 more an hour (552 when checked while fixing review findings). The third counts regular files in the data directory from inside the container; expect 2555 as read on 2026-12-04 and a little more now. Run the third only when no Dagster run is in progress (see the rules below). It must run inside the container because the data directory is owned by another uid with mode 0700, so `find` on the host gets "Permission denied".

To see the fields behind the medians, print the lines (`grep "checkpoint complete"` in place of `grep -c`) and save each log to a file. The fields to parse are `write=`, `sync=` and `total=`; unaccounted time is total minus write minus sync. The note's Method section has a script that does the parsing and prints the summary figures in the note.

The `pg_test_fsync` command shape, as recorded in the note:

```
docker run --rm --network none --user <uid>:<gid> -v <new directory>:/t \
  --entrypoint /usr/lib/postgresql/17/bin/pg_test_fsync <PostGIS image> \
  -f /t/pg_test_fsync.tmp -s 5
```

Run it three times with a new directory under `/mnt/data`, beside the data directory and not inside it, and once with a directory on the root volume as the control. Remove the directories afterwards and confirm they are gone.

Time and run rules, all read from `date -u` on luminosity, not the laptop:

- Do not run between 01:50Z and 04:30Z, or in the `pg_dump` window of about 15:20Z to 16:10Z.
- Check Dagster first and run only when no run is in progress (statuses STARTED, QUEUED, STARTING, NOT_STARTED, CANCELING).
- Never interrupt a running job to take a measurement.
- This story's runs were 04:36:50Z to 04:49:57Z on 2026-12-04.

## Likely questions

- Why a throwaway container? `pg_test_fsync` is not installed on the host, only in the PostGIS image. A separate container with `--rm` and no network leaves the running database container alone, so no restart or health change.
- Why a file outside the data directory? The data directory belongs to another uid with mode 0700 and must not be written to. A new directory on the same `/mnt/data` filesystem uses the same device, journal and bridge, so the latency is the same, and removing it cannot touch database files.
- Why the root-volume control? It shows what fsync costs on a local SSD (411 us and 793 us) under the same container and command, so the data volume's 325 and 1,125 times higher figures come from the disk and not from the tool or the container. The `sdb` readings around the control matched those around the data runs, which shows the load on `sdb` was not caused by the test.
- Why does log coverage start on 2026-11-28? The saved copy of the old PostGIS container log begins at the container's first start line at 05:11:05Z on 2026-11-28. Earlier lines were not kept, so earlier checkpoints are not in the evidence and none were invented. There is also a 204 s gap between the two saved old copies.
- Are the numbers reliable? They are a range, not a single figure. The three data-volume runs differ by more than an order of magnitude, and the disk was under heavy load (I/O pressure about 70%) with no Dagster run in progress. SMART data was not available without sudo.
- What is the next step? Not decided here. Options named in the note are a different disk for the data directory, a different `recovery_init_sync_method`, and finding what else loads the shared volume. Recording flush latency and I/O pressure during the next ship's `CHECKPOINT` would settle the first event, and the file count, `iostat` and pressure during the next recovery would settle the second.
