---
id: st-592f
title: "Update the design doc: Dagster webserver binds the tailnet address, not the LAN address"
type: chore
priority: P2
depends_on: []
discovered_from: st-66d1
touches: [docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/24a-deploy-config.md]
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

## Implementation Notes

- 2026-12-04T12:52:59.146Z: Jarrod's answer, 2026-12-04: keep tailnet. The Dagster webserver keeps binding luminosity's tailnet address. A worker updates the design doc and walkthrough 24a to say so, including the boot-time retry (Restart=on-failure every 30 s until tailscaled is up) and that luminosity.local cannot reach the UI while Tailscale is down. Tracked files must not contain the address itself.

## Questions

- 2026-11-22T03:29:36.484Z: Does the Dagster webserver keep binding luminosity's tailnet IPv4 (the FIRE_EXPOSURE_BIND_ADDR value set at H2 on 2026-11-22)? Trade-off: the tailnet bind fails at boot until tailscaled is up (Restart=on-failure retries every 30 s), and luminosity.local cannot reach the UI while Tailscale is down; the LAN bind (st-20e4's choice) has neither problem but is reachable from the whole LAN. Answer 'keep tailnet' and a worker updates the design doc and walkthrough 24a, or 'switch to LAN' and you change the vault item and this story closes.
