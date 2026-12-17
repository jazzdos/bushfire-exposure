---
id: st-4819
title: Confirm the postal areas file and the first daily run after the 2026-12-17 ship
type: chore
priority: P2
depends_on: [st-2b0c]
touches: [docs/ops-log.md, docs/walkthroughs/85-first-run-after-ship.md, tests/test_first_run_after_ship_records.py]
exclusive: false
created: 2026-12-17
updated: 2026-12-17
---

## Description

Follow-up to the ship story this depends on. The site is published only by the site_after_daily sensor after the daily_refresh run (02:17Z), and manual site runs are not allowed, so these checks run after the first daily run that follows the ship, inside 04:30Z to 15:00Z by the luminosity clock and with no Dagster run in progress. This closes the open acceptance criterion 4 of st-3975 and checks the append-only triggers of migration 7201 under a real daily run.

Checks, each once and read-only: the Dagster status and asset checks of the first daily_refresh run on the new release and of the site publish run that followed it; that the run wrote new meta.fetch_log rows (insert only) with no trigger error in the run logs; an HTTPS GET of data/postal_areas.geojson from the public site, recording the HTTP status, the feature count and the property set, against the ref.postal_area row count read on luminosity. Find the public site address from the repo (infra outputs or docs) without writing it into tracked files if it is an account-specific hostname. No manual partition or site run, no CloudFront invalidation, no bucket change. Never print or save secrets or container environment. The walkthrough number is 85.

## Acceptance Criteria

- [ ] The first daily_refresh run after the ship and the site publish run after it are SUCCESS with their asset checks recorded; the run wrote meta.fetch_log rows with no append-only trigger error
- [ ] data/postal_areas.geojson is served on the public site with HTTP 200 and holds one feature per ref.postal_area row with property poa_code_2021 only
- [ ] docs/ops-log.md has one new section with the readings and docs/walkthroughs/85-first-run-after-ship.md has the four walkthrough H2 headings; a records test pins both
- [ ] uv run pytest -q and the lint gate pass; scripts/scan-identity and scripts/scan-identity --history print nothing

## Implementation Plan

## Implementation Notes

## Questions
