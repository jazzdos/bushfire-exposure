---
id: st-592f
title: "Update the design doc: Dagster webserver binds the tailnet address, not the LAN address"
type: chore
priority: P2
depends_on: []
discovered_from: st-66d1
touches: [docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/24a-deploy-config.md, docs/walkthroughs/56-tailnet-bind-docs.md, tests/test_deploy_config.py]
exclusive: false
created: 2026-11-22
updated: 2026-12-04
parked_complexity: routine
---

## Description

At the st-66d1 first deploy (2026-11-22) the fire-exposure vault item's FIRE_EXPOSURE_BIND_ADDR holds luminosity's tailnet IPv4, set by Jarrod at H2. This reverses the design doc (lines 50 and 54) and st-20e4, which chose the LAN address because a tailnet bind fails when tailscaled is not up at boot. The design doc and 24a walkthrough still say LAN.

## Acceptance Criteria

- [ ] The design doc runtime section says the webserver binds the address in FIRE_EXPOSURE_BIND_ADDR
- [ ] which is luminosity's tailnet address as set at H2 on 2026-11-22
- [ ] and carries a dated note that this replaces the LAN address chosen in st-20e4
- [ ] The design doc and the 24a walkthrough name the boot-race risk (tailscaled late at boot
- [ ] Restart=on-failure every 30 s) and say luminosity.local cannot reach the UI when Tailscale is down
- [ ] Jarrod has confirmed the tailnet bind stays; if he prefers the LAN address
- [ ] the vault item changes instead and this story is closed

## Implementation Plan

# st-592f plan: the Dagster webserver binds the tailnet address (docs only)

Verified in the worktree `.worktrees/st-592f` (branch story/st-592f at 9c2631f). No code changes. A small doc test is added first.

## Verified facts

- Design doc `docs/plans/2026-11-20-bushfire-exposure-design.md`, section 4 "Runtime on luminosity":
  - line 50 says "`3000` on luminosity's LAN address (`FIRE_EXPOSURE_BIND_ADDR`, set outside tracked files)";
  - line 52 is the systemd unit bullet and already names `Restart=on-failure` and `RestartSec=30`;
  - line 54 says "LAN bind address" in the vault list.
  - Nothing else in the file says LAN for the bind. The other "LAN" matches are "LANCE" and "LANDGATE".
- `deploy/systemd/fire-exposure.service` has `Restart=on-failure` and `RestartSec=30`. So "Restart=on-failure every 30 s" is accurate.
- `docs/walkthroughs/24a-deploy-config.md` has two statements to fix:
  - line 99, H2 answer: "it is luminosity's LAN address";
  - line 107, "Will the stack start at boot?": "on a boot where the LAN address is not up yet".
  - Line 10 says only `${FIRE_EXPOSURE_BIND_ADDR}`, which is already neutral.
- Already correct, so leave untouched. These are dated history or already say tailnet:
  - `docs/walkthroughs/24b-first-deploy.md` lines 29 and 122. Both already record the tailnet deviation and name st-592f as the follow-up.
  - `docs/ops-log.md` line 9. Same: it already records the deviation and the follow-up.
  - `stories/st-20e4*` and `stories/st-66d1*` are history.
  - `docs/handoffs/*.patch` already says tailnet.
  - `deploy/compose.yaml`, `.env.tpl` and `AGENTS.md` have no LAN or tailnet bind claim.
- Walkthrough numbering:
  - `docs/walkthroughs/README.md` says NN is the board ref number from `docs/plans/2026-11-20-story-refs.md`.
  - The refs file has no entries for st-592f or for 50 to 54 (those walkthroughs exist anyway), and no test validates file names or numbers.
  - 54 is the latest and 55 is reserved for st-2bfd. So use the next free number, **56**: `docs/walkthroughs/56-tailnet-bind-docs.md`. The 24-series suffix convention is not needed.
- `scripts/scan-identity | md5sum` before edits is `5d7b15b2d34a3a0702b8c7b8c6797aa0` (8 lines, all under `stories/`). It must be identical after the edits.
- No `docs/decisions/` ADR covers the bind, so no ADR change. The note goes in the design doc.

## Steps

1. Test first. `tests/test_deploy_config.py`:
   - Add `DESIGN` and `WALKTHROUGH_56` path constants.
   - Add a doc-section tests block (see Batch 1). They fail now.
2. Design doc edits:
   - Line 50: the webserver publishes `3000` on the address in `FIRE_EXPOSURE_BIND_ADDR`. That is luminosity's tailnet address, set outside tracked files by Jarrod at H2 on 2026-11-22. Reachable over the tailnet only.
   - Add a dated note bullet in the same section. It says:
     - 2026-12-04: Jarrod confirmed the tailnet bind stays. It replaces the LAN address chosen in st-20e4.
     - Boot-race risk: if tailscaled is late at boot, the first `up` cannot bind and fails. `Restart=on-failure` with `RestartSec=30` retries every 30 s until it can.
     - `luminosity.local` cannot reach the UI while Tailscale is down.
   - Line 54: "LAN bind address" becomes "tailnet bind address".
   - Add "tailnet" wording to the systemd bullet only if it reads cleanly.
3. 24a walkthrough edits:
   - Line 99: the bind address is luminosity's tailnet address, set at H2 on 2026-11-22. It was first written as the LAN address. It must not appear in a tracked file.
   - Line 107: the first `up` fails to bind when tailscaled is late. `Restart=on-failure` retries every 30 s. `luminosity.local` cannot reach the UI while Tailscale is down.
   - Do not touch the history line about S24b not yet having run.
4. New walkthrough `docs/walkthroughs/56-tailnet-bind-docs.md`:
   - Title `# 56 Webserver binds the tailnet address`.
   - H2 sections, in this order: What changed, Why, How to check, Likely questions.
   - No em dashes. No addresses, home paths or ssh usernames.
5. Verify:
   - `uv run pytest -q tests/test_deploy_config.py`
   - `uv run pytest -q`
   - `uv run ruff check && uv run ruff format --check && uv run mypy`
   - `scripts/scan-identity | md5sum` equals `5d7b15b2d34a3a0702b8c7b8c6797aa0`.
   - Nothing is run on luminosity. The orchestrator commits.

## What the tests prove

- The design doc no longer says the current webserver bind is "luminosity's LAN address" or the "LAN bind address".
- The design doc names tailnet, `FIRE_EXPOSURE_BIND_ADDR`, st-20e4, 2026-11-22, 2026-12-04, `Restart=on-failure`, 30 s and `luminosity.local`.
- The 24a walkthrough has the same facts and no longer calls the address "luminosity's LAN address".
- Neither file contains an IPv4 literal other than 127.0.0.1.
- Walkthrough 56 has the required headings in order and no em dash.
- The unit's `Restart=on-failure` and `RestartSec=30` stay in sync with the prose. An existing or new assertion checks the unit text.

## Implementation Notes

- 2026-12-04T12:52:59.146Z: Jarrod's answer, 2026-12-04: keep tailnet. The Dagster webserver keeps binding luminosity's tailnet address. A worker updates the design doc and walkthrough 24a to say so, including the boot-time retry (Restart=on-failure every 30 s until tailscaled is up) and that luminosity.local cannot reach the UI while Tailscale is down. Tracked files must not contain the address itself.
- 2026-12-04T17:00:04.364Z: Lease heartbeat 1: build-flow still running in this session.
- 2026-12-04T17:15:23.519Z: Build-flow done: 1150 passed, 1 skipped; lint clean; scan-identity unchanged. Committed on story/st-592f; running story done.

## Questions

- 2026-11-22T03:29:36.484Z: Does the Dagster webserver keep binding luminosity's tailnet IPv4 (the FIRE_EXPOSURE_BIND_ADDR value set at H2 on 2026-11-22)? Trade-off: the tailnet bind fails at boot until tailscaled is up (Restart=on-failure retries every 30 s), and luminosity.local cannot reach the UI while Tailscale is down; the LAN bind (st-20e4's choice) has neither problem but is reachable from the whole LAN. Answer 'keep tailnet' and a worker updates the design doc and walkthrough 24a, or 'switch to LAN' and you change the vault item and this story closes.
