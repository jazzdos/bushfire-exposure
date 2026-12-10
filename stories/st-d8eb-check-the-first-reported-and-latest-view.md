---
id: st-d8eb
title: Check the first-reported and latest views after a building version change
type: bug
priority: P3
depends_on: []
discovered_from: st-d96e
touches: [tests/test_first_reported_views.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-10
---

## Description

Found while writing docs/method.md (st-d96e, walkthrough 69 Findings). mart.exposure_first_reported and mart.exposure_latest group by (date, profile, building version) and include every profile. osm_monthly loads a new building version on the 3rd, and the five-day lookback then recomputes recent dates under the new key from version 1, so the first-reported view can show a version 1 figure that was not reported on the day. docs/method.md gives a query for the figure reported on the day instead. st-d96e was documentation only and changed no behaviour. Whether the views should be restricted to profile default and the first building version of each date is a behaviour change for Jarrod to approve; this story first reproduces it.

## Acceptance Criteria

- [ ] A db-marked test seeds two building versions and exposure rows for the same date across the version change
- [ ] and asserts what mart.exposure_first_reported and mart.exposure_latest return for that date.
- [ ] If the test shows a figure that was not reported on the day
- [ ] the story records the result in a walkthrough and parks with the restrict-the-views option for Jarrod before any migration is written.
- [ ] scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

## Implementation Notes

## Questions
