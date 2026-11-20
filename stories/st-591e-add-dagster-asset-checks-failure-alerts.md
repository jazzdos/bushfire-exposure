---
id: st-591e
title: "Add Dagster asset checks, failure alerts and the heartbeat"
type: feature
epic: st-06c6
priority: P1
depends_on: [st-47d3, st-b2da]
touches: [src/fire_exposure/orchestration/**, tests/test_orchestration_checks.py, docs/walkthroughs/22-alerts.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 7 (Data checks; Alerting and logs).

- Asset checks on `hotspots` and `exposure_daily` that run the S19 SQL checks; blocking checks use `blocking=True` so downstream assets do not materialize.
- Freshness check: the newest `core.hotspot.acquired_at` is under 36 hours old.
- Run-failure sensor posting to `DISCORD_WEBHOOK_URL` (job, partition, failed step).
- After each successful `daily_refresh` run, a GET to `KUMA_PUSH_URL` (the monitor itself is human step H3, 36-hour heartbeat).
- Both URLs are secrets: read through `dagster.EnvVar`, never put in run config, and registered with `SecretFilter`.

## Acceptance Criteria

- [ ] A failing blocking check stops the downstream asset in a `materialize()` test (db test).
- [ ] Given a fake failed run, the sensor posts one message to a fake webhook containing the job name and partition.
- [ ] A successful run calls the fake Kuma URL once and a failed run does not.
- [ ] The freshness check fails when the newest hotspot is 37 hours old and passes at 35 (db test).
- [ ] Neither URL appears in captured logs, in the run's `run_config` or in any event log entry (db test).
- [ ] `docs/walkthroughs/22-alerts.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
