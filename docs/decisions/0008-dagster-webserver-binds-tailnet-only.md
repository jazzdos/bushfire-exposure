# 0008 The Dagster webserver binds to the tailnet address only

Status: accepted, 2026-11-22.

## Context

Dagster OSS has no login ([ADR 0001](0001-dagster-oss-over-airflow.md)), so
whoever can reach the webserver can use it. Story st-20e4 had chosen
luminosity's LAN address for the bind, to avoid a boot race with tailscaled:
a tailnet bind fails when tailscaled is not up. That choice exposes the UI to
the whole LAN.

Jarrod set the tailnet address at step H2 on 2026-11-22. The first deploy
confirmed one listener on port 3000, on the tailnet address and not on a
wildcard ([ops log](../ops-log.md#2026-11-22-first-deploy-to-luminosity)). He
confirmed on 2026-12-04 that the webserver keeps binding it
([walkthrough 56](../walkthroughs/56-tailnet-bind-docs.md)).

## Decision

The webserver publishes port 3000 only on the tailnet address. In
`deploy/compose.yaml` the port is `${FIRE_EXPOSURE_BIND_ADDR}:3000:3000`. The
address is held in the field `FIRE_EXPOSURE_BIND_ADDR` of the `fire-exposure`
item in the `luminosity` vault, and in no tracked file. Docs name the field
and never its value ([walkthrough 24a](../walkthroughs/24a-deploy-config.md)).

Compose refuses an empty value, with a guard in `x-required`, rather than
publish port 3000 on every address.

## Consequences

- If tailscaled is late at boot, the first `docker compose up` cannot bind
  and fails. `fire-exposure.service` has `Restart=on-failure` and
  `RestartSec=30`, so the unit retries every 30 s until the address exists.
- While Tailscale is down the UI is not reachable, not even through
  `luminosity.local`. Restore Tailscale first.
- Only tailnet peers can reach the UI.
- The address is a vault field, so the docs name the field only.
