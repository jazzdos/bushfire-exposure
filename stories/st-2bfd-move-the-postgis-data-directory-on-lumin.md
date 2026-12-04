---
id: st-2bfd
title: Move the PostGIS data directory on luminosity from the USB disk to the SSD
type: chore
priority: P2
complexity: hard
depends_on: [st-f0bf]
touches: [deploy, docs/ops-log.md, docs/walkthroughs]
exclusive: false
created: 2026-12-04
updated: 2026-12-04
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

## Questions
