---
id: st-6881
title: Enforce append-only on meta.fetch_log and meta.verify with triggers
type: chore
priority: P3
depends_on: []
discovered_from: st-204e
touches: [src/fire_exposure/sql/migrations/, tests/test_meta_append_only.py, docs/architecture.md]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---

## Description

Found while writing docs/architecture.md (st-204e). The migration comments in src/fire_exposure/sql/migrations/0801_landing.sql (meta.fetch_log) and 3001_verify.sql (meta.verify) say both tables are append only, but nothing enforces it: only mart.exposure_history and its version table have the BEFORE UPDATE OR DELETE triggers that 1801_exposure_history.sql adds (it raises 'mart.% is append only'). A grep of src/ finds no UPDATE or DELETE on either meta table (only meta.run is updated, by runlog.py), so enforcing the stated rule changes no current code path. Applied migrations are never edited, so the triggers go in a new migration numbered per AGENTS.md. Out of scope for st-204e, which may not change behaviour. Shipping the migration to luminosity is not part of this story; it goes out with the next ordinary ship.

## Acceptance Criteria

- [ ] A new migration under src/fire_exposure/sql/migrations/ adds BEFORE UPDATE OR DELETE triggers on meta.fetch_log and meta.verify that raise an exception naming the table
- [ ] following the 1801_exposure_history.sql pattern; no existing migration file changes.
- [ ] A db-marked test shows INSERT into each table still works and UPDATE and DELETE on each raise.
- [ ] docs/architecture.md (Database section) states that both tables are append only by trigger
- [ ] and tests/test_architecture_doc.py still passes with the new migration stem named in the doc.
- [ ] docs/walkthroughs/NN-<slug>.md has the four walkthrough H2 headings; no new or changed file contains an em dash; scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
