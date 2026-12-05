---
id: st-2bfd
title: Move the PostGIS data directory on luminosity from the USB disk to the SSD
type: chore
priority: P2
complexity: hard
depends_on: [st-f0bf, st-1950]
touches: [deploy, docs/ops-log.md, docs/walkthroughs]
exclusive: false
created: 2026-12-04
updated: 2026-12-05
parked_complexity: hard
---

## Description

st-7b54 (docs/research/2026-12-04-postgis-fsync-latency.md) found that the PostGIS data directory on luminosity sits on /mnt/data, a rotational disk behind a USB bridge that media services share, with fdatasync taking 43 to 549 ms per 8 kB write against 0.4 ms on the root SSD. That slows every checkpoint, ship and crash recovery, and the sort spills of the exposure query. The data directory is about 850 MB and the root SSD filesystem had 232 GB free on 2026-12-04. Jarrod approved the move on 2026-12-04. Move the data directory to a new directory on the root SSD filesystem and point the PostGIS bind mount at it. Rules: stop the stack cleanly first (the running compose carries the 60 s stop_grace_period from st-1551) and copy only a cleanly shut down data directory, preserving owner, mode and permissions; keep the old directory on /mnt/data untouched as the rollback path until every check passes, and say in the ops-log how and when it can be removed; never 01:50Z to 04:30Z or 15:20Z to 16:10Z by the luminosity clock, never with a Dagster run in progress, never interrupt a run. If the new directory needs sudo or a human-made directory (human step H7 covers luminosity data dirs), park with the exact commands for Jarrod. The path on luminosity must come from untracked host config (an env value), not from tracked files. Tracked files get no container names or ids, IPs, home paths, ssh usernames or the MAP_KEY. Do not change PostgreSQL settings.

## Acceptance Criteria

- [ ] Before the stop
- [ ] a pg_dump taken that day exists on luminosity and pg_restore --list reads it
- [ ] and row counts of core.hotspot
- [ ] ref.building
- [ ] ref.mesh_block
- [ ] mart.exposure_current and the exposure history table are recorded
- [ ] After the move
- [ ] findmnt on the PostGIS bind-mount source shows the root SSD filesystem
- [ ] the old PostGIS log shows a clean shutdown and the new log has no automatic recovery line
- [ ] After the move
- [ ] the same row counts match the counts taken before the stop
- [ ] all containers are healthy and the code location loads
- [ ] pg_test_fsync on the new filesystem (temporary file outside the data directory
- [ ] removed afterwards) and one manual CHECKPOINT time are recorded and compared with the st-7b54 figures
- [ ] docs/ops-log.md has a dated entry with the readings and the rollback path
- [ ] and docs/walkthroughs/<NN>-postgis-data-on-ssd.md has the H2 sections What changed
- [ ] Why
- [ ] How to check and Likely questions
- [ ] uv run pytest -q and the lint gate pass and scripts/scan-identity adds no line

## Implementation Plan

## Implementation Notes

- 2026-12-05T03:57:41.388Z: Jarrod's answers, 2026-12-05: (1) approved: create /srv/fire-exposure/pg with a one-off root container through the docker group (sudo is not available without a password since media-server ADR 0010), with owner 1000:1000 mode 0755 on /srv/fire-exposure and owner 999:1000 mode 0700 on pg, as in the park question. (2) approved: copy the cleanly stopped data with a throwaway non-root uid 999 container with no network, then compare owner, group, type, mode and size of every path in both trees. (3) split, option (a): st-1950 makes the bind-mount source a required value read from an untracked host env file and merges first. This story then writes the host env file with the old path, ships main (no behaviour change), takes the AC1 readings, stops the stack cleanly, creates the directory, copies, points the host env file at the new path, starts the stack and checks AC2 to AC6. Time rules unchanged: never 01:50Z to 04:30Z or 15:20Z to 16:10Z, never with a Dagster run in progress.

## Questions

- 2026-12-04T16:18:12.321Z: Two blockers stop this story. I checked both read-only on luminosity between 16:14Z and 16:20Z on 2026-12-04 and changed nothing. Please answer both parts.

1. Creating the directory needs sudo, and the copy needs root or the postgres uid.
- The root SSD filesystem is /dev/mapper/ubuntu--vg-ubuntu--lv (ext4 on /, 232G free). Outside the home directory, nothing on it is writable by the login user (1000:1000): /, /srv, /opt and /var/lib are root:root 0755.
- The current data directory /mnt/data/fire-exposure/pg is 999:1000, mode 0700. uid 999 is postgres in the PostGIS image. It holds 30 directories (999:999, 0700) and 2552 files (999:999, 0600), 836,692,054 bytes in total.
- The login user cannot read that directory and cannot create a directory owned by 999.

The luminosity precedent is /srv/envhealth: a directory under root-owned /srv, owned by the login user. Following it, please run these on luminosity:

```
sudo mkdir -p /srv/fire-exposure/pg
sudo chown 1000:1000 /srv/fire-exposure
sudo chmod 0755 /srv/fire-exposure
sudo chown 999:1000 /srv/fire-exposure/pg
sudo chmod 0700 /srv/fire-exposure/pg
```

You can pick another path instead. It goes only into untracked host config.

With that directory in place, the copy needs no root if it runs as the owner of the data. After the clean stop it would be:

```
docker run --rm --network none --user 999:999 -v /mnt/data/fire-exposure/pg:/src:ro -v /srv/fire-exposure/pg:/dst <pinned PostGIS image> cp -a /src/. /dst/
```

A manifest diff of both trees (owner, group, type, mode and size for each path) would then check the copy. Either approve this non-root uid 999 container for the copy, or say that you will run `sudo cp -a /mnt/data/fire-exposure/pg/. /srv/fire-exposure/pg/` yourself during the stop.

2. The compose change cannot be shipped inside this story.
- deploy/ship.sh exits unless the sha is on main (`git merge-base --is-ancestor "$SHA" main`). Walkthrough 50 already rejected shipping a story branch.
- The merge mode in .agents/shousper-stories/config.json is self, so this branch reaches main only when the story is done. That is after the move the change is meant to enable.

Choose one:
- (a) Split the story (recommended). This story keeps only the tracked change and self-merges:
  - the bind-mount source in deploy/compose.yaml becomes `${FIRE_EXPOSURE_PG_DATA:?...}`, a required value with no default;
  - deploy/ship.sh and deploy/systemd/fire-exposure.service read the value from the untracked ~/.config/fire-exposure/host.env (the directory already holds logrotate.conf);
  - tests go in tests/test_deploy_config.py, and walkthrough 55 describes the change.

  A follow-up ops story then does the move, as st-1551 and st-f0bf did. It writes host.env with the old path and ships main, which changes no behaviour. In the 16:10Z to 00:30Z window it takes the AC1 readings, stops the stack cleanly, copies the data, sets host.env to the new path and starts the stack. It records AC2 to AC5 in docs/ops-log.md and its own walkthrough.
- (b) Keep one story. The orchestrator self-merges the tracked commit to main before the move, then ships main and moves inside this story, with the readings in a second merge.
- (c) Ship the story-branch commit by bypassing the main check. Not recommended.

Why no default for the value: if the host value went missing after the move, a default equal to the old path would start PostGIS on the stale rollback copy without any error. Every write since the move would be lost from the running database. A required value makes every compose call fail loudly instead, which matches the existing x-required guards.

A naming detail for AC1: backup.sh names each dump by luminosity's local date (AEDT). The dump taken at 2026-12-04 15:30:35Z is therefore 2026-12-05.dump, and 2026-12-04.dump was taken on 2026-12-03 at 15:30Z. The AC1 check will use the dump named by luminosity's local date on the day of the move, read with pg_restore --list.
