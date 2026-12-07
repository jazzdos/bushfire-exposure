---
id: st-34c7
title: Ship the hotspots conflict fix and confirm 2026-12-04 loads
type: chore
priority: P1
depends_on: [st-5b19]
discovered_from: st-5b19
touches: [docs/ops-log.md, docs/walkthroughs/63-hotspots-fix-shipped.md]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---
# Ship the hotspots conflict fix and confirm 2026-12-04 loads

## Description

Story st-5b19 changes `validate_slice` in `src/fire_exposure/load/hotspots.py` so that same-id FIRMS rows with differing values keep the higher-confidence, then higher-FRP row (a WARNING and a `conflicts_resolved` count) instead of refusing the body. That refusal failed the `hotspots` step for partition 2026-12-04 on the 2026-12-05, 12-06 and 12-07 ticks (one NOAA-20 body with two conflicting pairs), so 2026-12-04 has no hotspot slices and no exposure rows. Jarrod approved on 2026-12-07 shipping main once as soon as st-5b19 merges, inside 04:30Z to 15:00Z, with no manual partition run. Each daily tick covers the five days before the tick date, so the 2026-12-08 and 2026-12-09 ticks both cover 2026-12-04. The same ship puts the st-550e Emergency WA notice on the live site through the next sensor-requested site run. `deploy/ship.sh` ships only main commits, so this is a follow-up to st-5b19.

## Acceptance Criteria

- [ ] Main (containing st-5b19) is shipped once with `deploy/ship.sh <40-char sha>` after a clean `--dry-run`, with the preflight and post-ship readings recorded: luminosity clock inside 04:30Z to 15:00Z, 0 runs in progress, no schedule tick within 90 minutes, stack healthy after, `current` and the code image at the shipped sha, code location LOADED, schedules and sensors (including `site_after_daily` RUNNING) unchanged.
- [ ] After the first daily tick that follows the ship, the 2026-12-04 `daily_refresh` run is SUCCESS, `core.hotspot_slice` holds all three sensors for 2026-12-04, the exposure mart has 2026-12-04 rows, and the conflicts resolved for that body (expected 2) are recorded from the run's logs or metadata.
- [ ] The sensor-requested site run for that tick succeeded and the live `index.html` on the distribution contains the `emergency-wa-notice` element and the Emergency WA link.
- [ ] `docs/ops-log.md` has a section `## 2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded` (date of the confirming tick if later) and `docs/walkthroughs/63-hotspots-fix-shipped.md` exists with the four walkthrough H2 sections, and a test pins both.
- [ ] `uv run pytest -q` and the lint gate pass, and `scripts/scan-identity` prints nothing.

## Orchestrator context (2026-12-07, from the worker session)

- Two segments, like st-168e: segment A ships (inside 04:30Z to 15:00Z on the day st-5b19 merges, or the next day after 04:30Z); segment B reads the results after the next daily tick (02:17Z, five partition runs) has finished and the sensor's site run is done. Agents never wait for hours; the orchestrator schedules segment B.
- Reach the host with `ssh luminosity`. Never act from 01:50Z to 04:30Z or 15:20Z to 16:10Z. Never act with a Dagster run in progress and never interrupt a run. The ship is one-shot, never retried; roll back to the previous release only if the stack is unhealthy, once. No manual partition run, no manual site run, no S3 upload or CloudFront invalidation by hand. If 2026-12-04 still fails after the 2026-12-09 tick, record the readings and return needsHumanInput.
- Precedents: st-168e segment A and B readings and helpers in `/private/tmp/claude-501/s/467597011005/scratchpad/st-168e/` (gq-remote.sh for read-only GraphQL through the webserver container), st-2bfd and st-168e ops-log sections and their record tests.
- Never print or save secrets or any container environment (MAP_KEY, DSN, POSTGRES_PASSWORD, AWS keys). Tracked files never hold an IP, a home path, an email, an ssh username or a 12-digit number. No em dashes in prose.
- Gates: `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`. Colima and the test database are running on lux.
- Board files under `stories/` are CLI-only. Agents do not commit; the orchestrator commits.
