---
id: st-88bf
title: Fail the restore check when restored foreign keys or views are missing
type: bug
priority: P2
depends_on: []
discovered_from: st-fbdf
touches: [deploy/backup/restore-test.sh, tests/test_restore_live.py, docs/runbooks/restore-local.md]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

deploy/backup/restore-test.sh tolerates every pg_restore error that mentions ref because the nightly dump leaves out the ref schema. tests/test_restore_live.py (st-fbdf) shows that a restore where ref.building_version is missing or was reloaded with different version ids loses the three mart foreign keys to ref.building_version (exposure_computed exposure_history and exposure_history_version) with errors that all mention ref. The row counts still match so restore-test.sh reports success. ref.building_current and mart.exposure_current can also be missing with no pg_restore error. The fix belongs in the restore check not in st-fbdf which was limited to tests and runbook text. Add an object inventory comparison (constraints views and sequences in meta core and mart) between the source and the restored database or an equivalent count so a lost foreign key fails the check.

## Acceptance Criteria

- [ ] restore-test.sh exits non-zero when a restored database lacks a foreign key or view that the source database has
- [ ] A db-marked test reproduces the st-fbdf B2 case and shows the check failing
- [ ] The tolerated-error rule for errors that mention ref stays in place for the ordinary nightly test
- [ ] docs/runbooks/restore-local.md Check it worked names the new failure

## Implementation Plan

## Implementation Notes

## Questions
