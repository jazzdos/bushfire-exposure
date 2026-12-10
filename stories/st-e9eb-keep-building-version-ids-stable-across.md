---
id: st-e9eb
title: Keep building version ids stable across a live restore
type: task
priority: P2
depends_on: []
discovered_from: st-fbdf
touches: [docs/runbooks/restore-local.md, tests/test_restore_live.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

ref.building_version.version_id is a serial. mart.exposure_computed mart.exposure_history and mart.exposure_history_version refer to it by foreign key. The nightly dump leaves out the ref schema so the live restore route in docs/runbooks/restore-local.md Part B reloads ref before pg_restore and depends on the reload giving the same version ids. tests/test_restore_live.py (st-fbdf) case B3 shows that a reload that assigns id 2 where the source had id 1 loses the three foreign keys. Options: dump ref.building_version and ref.abs_edition (small tables) with the nightly dump; or have ref load-osm accept an explicit version id; or document a manual id check before pg_restore. Choosing among them may need Jarrod if it changes what the nightly dump holds (ADR 0009 covers the off-site copy of the newest dump).

## Acceptance Criteria

- [ ] A live restore that follows the runbook keeps all three mart foreign keys to ref.building_version
- [ ] A db-marked test covers a source database whose building version id is not 1
- [ ] docs/runbooks/restore-local.md Part B states how the version ids are kept

## Implementation Plan

## Implementation Notes

## Questions
