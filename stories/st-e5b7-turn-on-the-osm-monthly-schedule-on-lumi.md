---
id: st-e5b7
title: Turn on the osm_monthly schedule on luminosity
type: chore
priority: P2
depends_on: [st-83f8]
discovered_from: st-b2da
touches: [docs/ops-log.md]
exclusive: false
created: 2026-11-21
updated: 2026-11-21
---

## Description

st-b2da (S21) defines two Dagster schedules, daily_refresh and osm_monthly, both left at the default STOPPED status so dagster dev on lux never fetches. S25 (st-83f8) turns on daily_refresh after the first full WA load, but no story turns on osm_monthly (cron 41 3 3 * * UTC, threshold_mb 1500), so after deploy the OSM buildings layer would never refresh on its own. Out of scope for st-b2da, which only defines the schedules. On luminosity, through the deployed stack, start osm_monthly once the first OSM load from st-83f8 has landed, and record its next tick in docs/ops-log.md without container names or addresses.

## Acceptance Criteria

- [ ] In the deployed Dagster instance on luminosity
- [ ] `dagster schedule list` (or the GraphQL schedule state) shows osm_monthly as RUNNING.
- [ ] docs/ops-log.md has an entry recording that osm_monthly was started and its next tick time
- [ ] with no container names
- [ ] IP addresses or home paths.
- [ ] scripts/scan-identity prints nothing.

## Implementation Plan

## Implementation Notes

## Questions
