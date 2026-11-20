---
id: st-c9f1
title: Append exposure history only when content changes
type: feature
epic: st-bbd0
priority: P1
depends_on: [st-f5e9]
touches: [src/fire_exposure/exposure.py, src/fire_exposure/sql/migrations/18*, src/fire_exposure/sql/transforms/**, tests/test_exposure_history.py, docs/walkthroughs/18-history.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 5 (`mart.exposure_history`, re-run rule 4). An append-only table with the mart columns plus `run_id`, `computed_at`, `version_no` and `content_sha256` (sha256 over the rows of one (date, profile, building version), in key order). In the same transaction as the mart replace, a new history version for that (date, profile, building version) is inserted only when the hash differs from its latest history version. Views `mart.exposure_first_reported` and `mart.exposure_latest` give "what was reported on the day" and "the final answer", each per (date, profile, building version).
- Append-only is enforced by a `BEFORE UPDATE OR DELETE` row trigger and a `BEFORE TRUNCATE` statement trigger that raise, not by `REVOKE`, because tests and the deployed stack connect as a superuser, which `REVOKE` does not restrict.

## Acceptance Criteria

- [ ] Two identical runs for a date leave exactly one history version (db test).
- [ ] Replacing an NRT slice with SP and recomputing adds a second version and leaves the first unchanged (db test).
- [ ] `UPDATE`, `DELETE` and `TRUNCATE` on `mart.exposure_history` raise, run as the `postgres` superuser (db test).
- [ ] A run for the same date under a second building version adds a history version for that version and leaves the first version's history unchanged (db test).
- [ ] `mart.exposure_first_reported` returns the first version's rows and `mart.exposure_latest` the newest (db test).
- [ ] `docs/walkthroughs/18-history.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
