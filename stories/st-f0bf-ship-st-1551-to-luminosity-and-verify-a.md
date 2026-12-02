---
id: st-f0bf
title: Ship st-1551 to luminosity and verify a clean PostGIS restart
type: chore
priority: P2
depends_on: [st-1551]
discovered_from: st-1551
touches: [docs/ops-log.md, docs/walkthroughs/52-postgis-clean-restart.md]
exclusive: false
created: 2026-12-02
updated: 2026-12-02
---

## Description

st-1551 adds a 60 s postgis stop_grace_period in deploy/compose.yaml, --no-deps on the migrate step and a CHECKPOINT step before the restart in deploy/ship.sh. Its first two acceptance criteria (a ship leaves no crash recovery, shown by a clean shutdown in the PostGIS log) need a real ship. deploy/ship.sh packages the shipped commit with git archive and accepts only commits on main, so that ship can only run after st-1551 merges. This story carries those two criteria. Jarrod approved the verification ship on 2026-12-02. Rules: read the clock on luminosity; never ship between 02:10Z and 04:00Z, never between 2026-12-03T03:00Z and the end of the first osm_monthly run (tick 03:41Z), never with a Dagster run in progress, and never interrupt a run. Ship the st-1551 merge commit or a later main commit that does not contain st-845d (check git log <sha> -- src/fire_exposure/sql/transforms/exposure_daily.sql). Run deploy/ship.sh from a checkout whose ship.sh is the st-1551 version. Before the ship, record the release, container health, Dagster runs in progress and the postgis stop timeout (docker inspect HostConfig.StopTimeout). Capture the old PostGIS container log before ship.sh removes it, because up recreates the container. After the ship, check the new log for any automatic recovery line, the new stop timeout (60), the release, healthy containers and that the code location loads. Tracked files get no container names or ids, IPs, home paths, ssh usernames or the MAP_KEY.

## Acceptance Criteria

- [ ] A ship of a main commit that contains st-1551 and not st-845d runs on luminosity under the approved time and run rules
- [ ] The old PostGIS log captured before removal shows the fast shutdown request followed by database system is shut down
- [ ] The new PostGIS log has no automatic recovery line and the new postgis stop timeout reads 60
- [ ] docs/ops-log.md has a dated entry with the readings and walkthrough 52 records the result under How to check
- [ ] uv run pytest -q and the lint gate pass and scripts/scan-identity adds no line

## Implementation Plan

## Implementation Notes

## Questions
