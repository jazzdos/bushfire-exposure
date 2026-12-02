# 52 PostGIS clean restart

## What changed

- `deploy/compose.yaml`: the `postgis` service gets `stop_grace_period: 60s`, with a comment giving the reason.
- `deploy/ship.sh`: the migrate step now runs `docker compose run --rm -T --no-deps code fire-exposure migrate`, so it does not recreate or restart PostGIS. A new step runs `docker compose exec -T postgis psql -U postgres -c CHECKPOINT` after the systemd units are installed and reloaded and before `systemctl --user restart fire-exposure.service`. The header step list now has 8 steps. `set -euo pipefail` is unchanged, so a failed checkpoint stops the ship before the restart.
- `tests/test_deploy_config.py`: four new tests. The PostGIS grace period is above 10 s and at least 30 s below `TimeoutStopSec`. The dry-run migrate line has `--no-deps` before the service name. The dry-run checkpoint line sits between `daemon-reload` and the restart. This walkthrough has its headings in order.
- `deploy/systemd/fire-exposure.service` is unchanged, `TimeoutStopSec=120` stays.

## Why

- Root cause: on 2026-11-28 `deploy/ship.sh` restarted the stack. PostgreSQL received a fast shutdown, which needs a checkpoint, and the default 10 s docker stop timeout killed it mid-checkpoint. The next start ran crash recovery for about 19 minutes (see `docs/walkthroughs/50-ship-osm-fallback.md`).
- A 60 s grace period gives the checkpoint time. The other three services take at most about 30 s to stop, so the total stays under `TimeoutStopSec=120`.
- `--no-deps` on migrate: `run` with dependencies can recreate the PostGIS container as part of the migrate step. The migrate step needs PostGIS already running and must not touch it.
- The explicit CHECKPOINT is needed for the first fixed ship. The running compose process and the existing PostGIS container were created with the old 10 s timeout, and a changed `stop_grace_period` applies only to a container created after the change. So the first restart still stops PostGIS with 10 s. A CHECKPOINT just before it leaves little work for the shutdown checkpoint. Later ships get the 60 s timeout and the CHECKPOINT keeps the stop short.
- Rejected: raising `TimeoutStopSec`. It limits systemd's wait for the whole stop, but docker still kills PostGIS after its own 10 s, so a larger value changes nothing for PostGIS.
- Rejected: waiting for PostGIS to be healthy before the restart. A health check says the server accepts connections. It does not make a stop shorter.

## How to check

Local gates, with Colima running and `scripts/db-up` run:

```
scripts/scan-identity
uv run ruff check && uv run ruff format --check && uv run mypy
uv run pytest -q
```

`scripts/scan-identity` prints only baseline lines, all in board files under `stories/`. This story adds none.

`deploy/ship.sh --dry-run <sha>` prints the checkpoint line between the `daemon-reload` line and the restart line, and `--no-deps` on the migrate line.

Verification ship: pending in story st-f0bf, recorded in docs/ops-log.md once a main commit containing this change is shipped.

## Likely questions

- Why is the CHECKPOINT step still needed once the grace period is set? The first ship after this change restarts a PostGIS container that was created with the old 10 s timeout. The CHECKPOINT shortens that stop. It also keeps later stops short.
- Why not raise `TimeoutStopSec` instead? Docker enforces the container stop timeout separately, so a longer systemd timeout does not stop docker killing PostGIS at 10 s.
- Does the checkpoint block writes? No. A CHECKPOINT flushes dirty buffers and normal sessions continue. Dagster runs should still be idle during a ship.
- What if PostGIS is not running when the checkpoint step runs? `exec` fails, the ship stops before the restart, and nothing is restarted. Start the stack, then ship again.
- Was this change shipped? Not yet. ship.sh ships only main commits, so the verification ship is story st-f0bf.
