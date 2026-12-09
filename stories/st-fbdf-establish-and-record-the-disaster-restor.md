---
id: st-fbdf
title: Establish and record the disaster restore into the live database
type: chore
priority: P3
depends_on: []
discovered_from: st-6ad4
touches: [docs/runbooks/restore-local.md, tests/test_restore_live.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---

## Description

docs/runbooks/restore-local.md (st-6ad4) gives the disaster restore into the live database as an outline only, marked not yet exercised. No script exists for it. deploy/backup/restore-test.sh restores the newest dump into a scratch database with pg_restore --no-owner --no-privileges and tolerates errors on objects that depend on the ref schema, because the dump excludes ref and the dagster database. No record shows whether fire-exposure migrate, run after a ref reload, recreates the ref-dependent view and the three foreign keys that fail during that restore. st-6ad4 was documentation only with no luminosity contact, so this was described as it is and not resolved there.

## Acceptance Criteria

- [ ] A test or a dated record of a restore of a dump into an empty local database (scripts/db-up)
- [ ] followed by the ref reload and fire-exposure migrate
- [ ] lists every object missing after pg_restore and whether migrate recreates it.
- [ ] docs/runbooks/restore-local.md states the live-restore steps that the record supports
- [ ] including any command needed to recreate objects migrate does not
- [ ] with the record's date; it still reads not yet exercised for luminosity unless an ops-log entry records a live restore.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
