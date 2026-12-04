# 56 Webserver binds the tailnet address

## What changed

- `docs/plans/2026-11-20-bushfire-exposure-design.md`, section "Runtime on luminosity": the webserver bullet now says port `3000` is published on the address in `FIRE_EXPOSURE_BIND_ADDR`, which is luminosity's tailnet address. The vault bullet says tailnet bind address.
- The same section has a new dated note (2026-12-04) after the systemd user unit bullet. It records that the tailnet address replaces the LAN address chosen in st-20e4, and adds two consequences: the boot race with tailscaled, and no UI through `luminosity.local` while Tailscale is down.
- `docs/walkthroughs/24a-deploy-config.md`: the H2 answer and the "Will the stack start at boot?" answer now say tailnet and describe the same boot behaviour.
- No code, compose, unit or vault change. Nothing was run on luminosity.

## Why

- Jarrod set the tailnet address in the `fire-exposure` item at H2 on 2026-11-22 and confirmed on 2026-12-04 that the webserver keeps binding it.
- st-20e4 chose the LAN address because a tailnet bind fails when tailscaled is not up at boot. That avoided the boot race, but it exposes the UI to the whole LAN. Dagster OSS has no login.
- The cost accepted: if tailscaled is late at boot, the first `docker compose up` cannot bind and fails, and `Restart=on-failure` with `RestartSec=30` retries every 30 s until tailscaled is up. While Tailscale is down, the UI is not reachable through `luminosity.local`.

## How to check

```
uv run pytest -q tests/test_deploy_config.py
```

Expected: all tests pass.

```
grep -n "luminosity's LAN address" docs/plans/2026-11-20-bushfire-exposure-design.md docs/walkthroughs/24a-deploy-config.md
```

Expected: no output.

```
scripts/scan-identity | md5sum
```

Expected: the same digest as before this story, `5d7b15b2d34a3a0702b8c7b8c6797aa0`.

## Likely questions

**Why not bind the LAN address?** st-20e4 chose it to avoid the boot race. That choice is reversed because it makes the UI reachable from the whole LAN, and Dagster OSS has no login. The tailnet limits it to Tailscale peers.

**What happens at boot if tailscaled is late?** The first `docker compose up` cannot bind the address and fails. systemd restarts the unit after 30 s, and keeps retrying every 30 s until tailscaled is up and the address exists.

**How do I reach the UI when Tailscale is down?** You cannot. `luminosity.local` does not work because the port is published only on the tailnet address. Restore Tailscale first.

**Where is the address kept?** In the `fire-exposure` item in the `luminosity` vault, field `FIRE_EXPOSURE_BIND_ADDR`. It is in no tracked file.
