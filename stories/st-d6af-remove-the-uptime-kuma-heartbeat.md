---
id: st-d6af
title: Remove the Uptime Kuma heartbeat
type: chore
priority: P2
depends_on: []
discovered_from: st-66d1
touches: [.env.tpl, deploy/compose.yaml, src/fire_exposure/orchestration/alerts.py, src/fire_exposure/orchestration/resources.py, src/fire_exposure/orchestration/definitions.py, tests/test_sp_catchup.py, tests/test_orchestration_checks.py, tests/test_deploy_config.py, docs/plans/2026-11-20-bushfire-exposure-design.md, AGENTS.md]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---

## Description

Jarrod decided on 2026-11-22 (during st-66d1) to drop Uptime Kuma for fire-exposure: no Kuma monitor is created, and the fire-exposure 1Password item holds KUMA_PUSH_URL as an empty field only so the current .env.tpl resolves. The code still carries the heartbeat: the kuma_heartbeat run-status sensor and ping_kuma in src/fire_exposure/orchestration/alerts.py, Alerts.kuma_push_url in resources.py, its EnvVar in definitions.py, KUMA_PUSH_URL in .env.tpl and deploy/compose.yaml, and tests in tests/test_sp_catchup.py, tests/test_orchestration_checks.py and tests/test_deploy_config.py. If the sensor were turned on with the empty URL it would fail after every successful daily_refresh run. Remove it; Discord failure alerts (run_failure_alert and the systemd OnFailure unit) stay. Out of scope for st-66d1, which only deploys main as it is. The empty vault field may be deleted only after a release without KUMA_PUSH_URL in .env.tpl is shipped to luminosity; that deletion is not part of this story.

## Acceptance Criteria

- [ ] grep -rniE 'kuma' src tests deploy .env.tpl prints nothing
- [ ] Alerts has no kuma_push_url field and the Definitions object has no kuma_heartbeat sensor; run_failure_alert and its tests are unchanged and pass
- [ ] .env.tpl has exactly four op:// references
- [ ] and tests/test_deploy_config.py asserts KUMA_PUSH_URL is absent from .env.tpl and deploy/compose.yaml
- [ ] The design doc's Uptime Kuma heartbeat line (section on alerts) and the Kuma item in the open-items list carry a dated note that Kuma was dropped on 2026-11-22
- [ ] and AGENTS.md no longer lists a Kuma monitor among the human steps
- [ ] A walkthrough in docs/walkthroughs/ for this story exists with the H2 sections What changed
- [ ] Why
- [ ] How to check
- [ ] Likely questions

## Implementation Plan

## Implementation Notes

## Questions
