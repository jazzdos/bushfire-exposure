---
id: st-bad4
title: Confirm how non-spatial Postal Area codes reach the published files
type: bug
priority: P3
depends_on: []
discovered_from: st-d96e
touches: [tests/test_poa_nonspatial.py, docs/method.md]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

Found while writing docs/method.md (st-d96e, walkthrough 69 Findings). ref.mesh_block.poa_code_2021 can hold a non-spatial code such as 9797 with no row in ref.postal_area (comment in src/fire_exposure/sql/migrations/1301_abs_reference.sql; the 2026-11-22 load skipped 9494 and 9797). Nothing in src/fire_exposure/sql/transforms/exposure_daily.sql or the mart schema excludes such a code, so an exposure row for it would reach mart.exposure_daily and the CSV files, and src/fire_exposure/publish/sql/poa_features.sql would give it a feature with a null geometry in data/exposure_latest.geojson. st-d96e was documentation only with no database access, so this was described in Known limits as what the code allows and not confirmed. Whether to exclude, label or keep such rows is Jarrod's choice once the behaviour is confirmed; this story confirms and records it.

## Acceptance Criteria

- [ ] A db-marked test seeds a mesh block whose poa_code_2021 has no ref.postal_area row
- [ ] runs the exposure transform and the site build
- [ ] and asserts what reaches mart.exposure_daily
- [ ] the CSV files and data/exposure_latest.geojson.
- [ ] docs/method.md Known limits states the confirmed behaviour with the test path
- [ ] and the walkthrough lists the exclude
- [ ] label or keep options for Jarrod.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
