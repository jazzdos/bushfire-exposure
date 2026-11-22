---
id: st-d6af
title: Remove the Uptime Kuma heartbeat
type: chore
priority: P2
depends_on: []
discovered_from: st-66d1
touches: [.env.tpl, AGENTS.md, deploy/compose.yaml, docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/39-remove-kuma-heartbeat.md, src/fire_exposure/orchestration/alerts.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/resources.py, tests/test_deploy_config.py, tests/test_orchestration_checks.py, tests/test_sp_catchup.py]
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

Story st-d6af: remove the Uptime Kuma heartbeat (code, config, tests, docs). All paths relative to the worktree ~/Documents/bushfire-exposure/.worktrees/st-d6af. Verified against the worktree: every file pointer in the story is accurate. Kuma references exist only in the files below, plus historical docs that stay unchanged (docs/ops-log.md, docs/handoffs/*.patch, docs/walkthroughs/22-alerts.md, 24a, 24b, 36, which are records of earlier stories). deploy/backup, deploy/systemd, deploy/logrotate, deploy/ship.sh, deploy/Dockerfile and scripts/ contain no Kuma references, so the AC grep over deploy is clean apart from deploy/compose.yaml line 74.

Two AC wrinkles resolved in the plan:
- The AC says `grep -rniE 'kuma' src tests deploy .env.tpl` prints nothing, yet tests/test_deploy_config.py must assert that KUMA_PUSH_URL is absent from .env.tpl and deploy/compose.yaml. A literal name in the test would match the grep (-i, and comments count). Resolution: the test builds the retired variable name by string concatenation (for example "KU" + "MA_PUSH_URL") with a comment that does not contain the word, so the grep stays empty and the absence is still asserted.
- `.env.tpl` must have exactly four op:// references. Its header comment currently contains the text `op://`, so a naive `grep -o 'op://'` count would give five. Reword that comment to avoid the literal `op://`, leaving exactly four occurrences in the file.

Steps (one batch, three independent tasks; implementers must not commit and must not run the full suite):
1. TDD tests first, then code. Tests: tests/test_orchestration_checks.py, tests/test_sp_catchup.py, tests/test_deploy_config.py. Code: src/fire_exposure/orchestration/alerts.py, resources.py, definitions.py, .env.tpl, deploy/compose.yaml.
   - test_deploy_config.py: drop the retired variable from DUMMY_ENV; in test_compose_never_guards_a_secret drop the fourth secret name; in test_code_service_mounts_data_and_logs_and_gets_the_secrets iterate only FIRMS_MAP_KEY and DISCORD_WEBHOOK_URL; in test_env_tpl_names_each_secret_in_the_fire_exposure_item list exactly four keys. New tests: (a) the assembled retired name is not in .env.tpl text, (b) not in deploy/compose.yaml text, (c) .env.tpl text contains exactly four `op://` occurrences. These prove AC 3 and 4.
   - test_orchestration_checks.py: delete the retired URL constant, the three heartbeat tests, the heartbeat scrub test, the ping half of test_malformed_urls_are_scrubbed_from_request_construction, the EnvVar assertions for the push URL, the DAILY_SCHEDULE test (the constant is only used by the heartbeat), and the now-unused _success_context and fine_asset helpers. Keep boom_asset, _run, _context and everything the run_failure_alert tests use, unchanged. Alerts(...) is built with webhook_url only. test_sensors_are_registered_and_stopped expects {"run_failure_alert"}. test_alert_urls_stay_out_of_runs_logs_and_captured_output keeps the Discord-URL leak assertions and drops the heartbeat ping block and the push-URL env var. Update the module docstring. Proves AC 2.
   - test_sp_catchup.py: alert_env fixture sets only DISCORD_WEBHOOK_URL.
   - alerts.py: delete ping_kuma, kuma_heartbeat and DAILY_SCHEDULE; rewrite the module docstring to describe the single webhook. resources.py: remove Alerts.kuma_push_url, make secrets() return [webhook_url] if non-empty, fix docstrings. definitions.py: Alerts(webhook_url=...) only; sensors=[alerts.run_failure_alert]. .env.tpl: delete the push URL line and reword the op:// comment. deploy/compose.yaml: delete the push URL environment line in the code service.
2. Docs. docs/plans/2026-11-20-bushfire-exposure-design.md: in the Alerting section heartbeat bullet and the section 13 1Password open item, add a dated note that Kuma was dropped on 2026-11-22; optionally tidy the Records paragraph and the M4 table row. AGENTS.md: remove 'Kuma monitor' from the human-steps line (note H3 retired 2026-11-22 so H1 to H7 numbering stays valid) and 'Kuma,' from the M4 status line.
3. Walkthrough docs/walkthroughs/39-remove-kuma-heartbeat.md (39 is the next unused NN; story-refs has no entry for st-d6af, and 33 and 37 are reserved for other stories) with H2 sections What changed, Why, How to check, Likely questions, in that order. Notes that the empty vault field stays until a release without the variable in .env.tpl ships to luminosity (not part of this story).

Verification (final stage, not implementers): `grep -rniE 'kuma' src tests deploy .env.tpl` prints nothing; `grep -o 'op://' .env.tpl | wc -l` is 4; `uv run pytest -q`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity` prints only the known stories/** baseline lines; stories/** untouched.

## Implementation Notes

## Questions
