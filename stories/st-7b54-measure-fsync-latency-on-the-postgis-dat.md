---
id: st-7b54
title: Measure fsync latency on the PostGIS data volume on luminosity
type: chore
priority: P2
depends_on: []
discovered_from: st-f0bf
touches: [docs/research/2026-12-04-postgis-fsync-latency.md, docs/walkthroughs/53-fsync-latency.md]
exclusive: false
created: 2026-12-02
updated: 2026-12-04
---

## Description

PostgreSQL on luminosity spends far longer in fsync than its write volume explains. On 2026-12-02 a routine timed checkpoint synced 42 buffers in 15.3 s (total 66 s). The ship's CHECKPOINT took 24.4 s although its buffer write and sync came to 0.3 s, and the shutdown checkpoint took 7.9 s for 14 buffers. On 2026-11-28 crash recovery spent about 19 min syncing the data directory. Slow fsync lengthens every ship's CHECKPOINT and shutdown, and any crash recovery. st-f0bf found this while verifying st-1551 and it is out of that story's scope. Measure only: do not change PostgreSQL settings or the host. Run anything that writes to disk outside 01:50Z to 04:30Z and the pg_dump window (about 15:20Z to 16:10Z), with no Dagster run in progress, and never interrupt a run. Tracked files get no container names or ids, IPs, home paths, ssh usernames or the MAP_KEY.

## Acceptance Criteria

- [ ] docs/research/ has a note that summarises the checkpoint log lines on luminosity since 2026-11-28 with the median and maximum write and sync and total seconds
- [ ] The note records pg_test_fsync output for the PostGIS data volume on luminosity run under the time and run rules in the description
- [ ] The note names the device and filesystem behind the data volume and says whether fsync latency explains the 24 s CHECKPOINT on 2026-12-02 and the 19 min recovery on 2026-11-28
- [ ] docs/walkthroughs/<NN>-fsync-latency.md exists with the H2 sections What changed and Why and How to check and Likely questions
- [ ] uv run pytest -q passes and scripts/scan-identity adds no line

## Implementation Plan

# st-7b54 plan: measure fsync latency on the PostGIS data volume

No code change and no new test. Walkthrough-structure tests exist only for some walkthroughs (19, 47, 24a, 52 and a few others), not for every one, so the convention is not applied to all and no test is added for the new walkthrough. `uv run pytest -q` is run only as a gate.

## Verified facts (worktree `.worktrees/st-7b54`, checked 2026-12-04 02:55Z)

- Files in `docs/research/`: `2026-11-23-exposure-query-plans.md`, `2026-11-28-exposure-join-order.md`. New note: `docs/research/2026-12-04-postgis-fsync-latency.md` (use the date the note is written if it is later).
- Walkthrough number: 53. Walkthroughs 49 to 52 were numbered sequentially for discovered stories (49 st-e5b7, 50 st-ae73, 51 st-845d, 52 st-1551); `docs/plans/2026-11-20-story-refs.md` has no entry for them. Main has no 53. New file: `docs/walkthroughs/53-fsync-latency.md`, title `# 53 fsync latency on the PostGIS data volume`, four H2 sections in order: What changed, Why, How to check, Likely questions. No em dashes (U+2014).
- `scripts/scan-identity` prints 8 lines on main, all under `stories/`. Record before edits and require byte-identical output after.
- Log sources on luminosity (read-only):
  - The old PostGIS container's log was copied by st-f0bf to the logs directory (`~/logs/fire-exposure/`) as `old-postgis-20261202-full.log` (444 KB, 1168 `checkpoint complete` lines, first line 2026-11-28 05:11:05Z, so it covers the 2026-11-28 crash recovery) and `old-postgis-20261202-follow.log` (the ship-time tail: the 06:58:32Z CHECKPOINT of 24.441 s and the 06:58:44Z shutdown checkpoint of 7.880 s). The two overlap at the end, so de-duplicate by timestamp.
  - The new container (created about 2026-12-02 06:58Z) has its own json-file log (max-size 10m, max-file 5), read with `docker logs`. At 02:55Z on 4 Dec it held 527 checkpoint lines from 2026-12-02 07:04Z.
  - Coverage to state in the note: 2026-11-28 05:11Z to the reading time on 2026-12-04, with a seam at the container recreate on 2026-12-02 06:58Z. Nothing before 2026-11-28 05:11Z exists in a log copy. Do not invent lines.
- Data volume: a bind mount of a directory on the `/mnt/data` filesystem into the container's data directory. `/mnt/data` is `/dev/sdb1`, ext4, `rw,noatime`, 7.3 TB, 73% used. `sdb` is rotational (ROTA 1), reported write cache `write back`, behind a USB bridge (sysfs path under `usb2`, vendor JMicron, model Generic). The OS volume is `sda` (ROTA 0, LVM, ext4 root) and serves as a control. The data volume is shared with other host services, so contention is likely: `/proc/pressure/io` showed `some avg10=17.55` at 02:55Z. `sudo -n smartctl` needs a password, so SMART data is unavailable; the note says so.
- PostgreSQL 17.5 settings read: `fsync on`, `wal_sync_method fdatasync`, `synchronous_commit on`, `full_page_writes on`, `wal_level replica`. Do not change them.
- `pg_test_fsync` is not on the luminosity host. It is at `/usr/lib/postgresql/17/bin/pg_test_fsync` inside the PostGIS image, which is on the host. Run it in a separate throwaway container from that same image, mounting a NEW directory on the same `/mnt/data` filesystem (sibling of, not inside, the PostgreSQL data directory). This does not touch the running database container. The data directory is owned by another uid with mode 0700 and must not be written to.
- Read-only Dagster check that works: python3 inside the Dagster webserver container posting to `http://localhost:3000/graphql` with `{runsOrError(filter:{statuses:[STARTED,QUEUED,STARTING,NOT_STARTED,CANCELING]}){__typename ... on Runs{results{runId status}}}}`. It returned an empty list at 02:55Z.
- Time rules (all `date -u` ON luminosity): the 01:50Z to 04:30Z window and the pg_dump window (about 15:20Z to 16:10Z) forbid disk writes. The pg_test_fsync batch runs only between 04:35Z and 14:30Z, with no Dagster run in progress, and never interrupts a run.
- Tracked files must contain no container names or ids, IPs, home paths, ssh username or MAP_KEY. Say "the PostGIS container", "luminosity", "the data volume", "the logs directory". The 24 s, 7.9 s and 19 minute figures come from the logs and the 2026-11-28 entry in docs/ops-log.md.

## Steps

1. Batch 1 (read-only, runnable now): task A parses the checkpoint lines into a data file and statistics in the scratchpad; task B reads the device, filesystem, settings and load. Neither writes to luminosity.
2. Batch 2 (only after 04:35Z on luminosity, finish before 14:30Z): task C runs pg_test_fsync 3 times on the data volume and once on the OS volume as a control, samples iostat and I/O pressure, removes the temp files and verifies removal. If the clock is outside the window it does nothing and returns the earliest start. No agent sleeps for hours.
3. Batch 3 (after batch 2): task D writes `docs/research/2026-12-04-postgis-fsync-latency.md` and `docs/walkthroughs/53-fsync-latency.md`, runs the gates, checks scan-identity is byte-identical and the hygiene grep is clean.

## What the checks prove

- The note's tables are reproducible from the saved log lines (task A keeps its script in the scratchpad, not the repo).
- `uv run pytest -q` (Colima up, `scripts/db-up` run) proves nothing else broke; no new test because no code changes.
- Identical `scripts/scan-identity` output proves no identity strings were added.
- A grep of the two new files for container names, `/Users`, `/home`, the ssh username, IPs, `MAP_KEY` and U+2014 proves the hygiene rule.
- The `ls` of the temp directories on luminosity after cleanup proves the measurement left no residue.

## Batches

Batch 1: tasks A and B (read-only). Batch 2: task C. Batch 3: task D.

## Implementation Notes

- 2026-12-04T03:40:20.526Z: Claim kept alive at 03:40Z: batch 1 (read-only) launched at about 03:00Z; the pg_test_fsync batch waits for 04:35Z on luminosity.
- 2026-12-04T04:36:24.011Z: No-write window on luminosity has ended; pg_test_fsync batch can start at 04:36Z.
- 2026-12-04T05:16:35.263Z: Claim kept alive at 05:16Z: the pg_test_fsync and write-up run (second build-flow run) is in progress.
- 2026-12-04T05:56:35.576Z: Claim kept alive at 05:56Z: the pg_test_fsync and write-up run (second build-flow run) is in progress.
- 2026-12-04T06:36:35.892Z: Claim kept alive at 06:36Z: the pg_test_fsync and write-up run (second build-flow run) is in progress.
- 2026-12-04T06:53:09.181Z: Build done (wf_d02188d0-78c, wf_c1dc61e5-243), both reviewed clean, full suite 1144 passed, lint clean, scan-identity unchanged at 8 lines. pg_test_fsync ran 04:36:50Z to 04:49:57Z with no Dagster run in progress; temp files removed and checked. Verdicts: partly explains both the 24.441 s CHECKPOINT and the 2026-11-28 recovery. Committed on story/st-7b54; running story done.

## Questions
