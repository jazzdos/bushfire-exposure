---
id: st-1551
title: Stop deploy/ship.sh restarts from killing PostgreSQL mid-checkpoint
type: chore
priority: P2
depends_on: []
discovered_from: st-ae73
touches: [deploy/compose.yaml, deploy/systemd/fire-exposure.service, deploy/ship.sh]
exclusive: false
created: 2026-11-28
updated: 2026-11-28
---

## Description

The st-ae73 ship (2026-11-28) recreated the PostGIS container in the migrate step, then the service restart sent a fast shutdown to PostgreSQL and the stop timeout cut it off during a checkpoint. PostgreSQL ran crash recovery (fsync step about 19 minutes), and the stack was down from about 05:11:53Z to 05:31:25Z. Every ship can repeat this, and st-845d needs its own ship. Options: a postgis stop_grace_period in deploy/compose.yaml kept under TimeoutStopSec=120 in deploy/systemd/fire-exposure.service, --no-deps on the migrate step in deploy/ship.sh so it does not recreate PostGIS, or ship.sh waiting for PostGIS to be healthy before it continues.

## Acceptance Criteria

- [ ] A ship of a docs-only or no-migration change on luminosity does not leave PostgreSQL in crash recovery
- [ ] shown by a clean shutdown line in the PostGIS log
- [ ] The chosen stop grace period
- [ ] if any
- [ ] is below TimeoutStopSec in deploy/systemd/fire-exposure.service
- [ ] uv run pytest -q and uv run ruff check && uv run ruff format --check && uv run mypy pass
- [ ] scripts/scan-identity prints no new line

## Implementation Plan

## Implementation Notes

## Questions
