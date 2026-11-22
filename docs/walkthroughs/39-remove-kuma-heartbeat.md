# 39 Remove the Uptime Kuma heartbeat

## What changed

- `src/fire_exposure/orchestration/alerts.py`: removed the `kuma_heartbeat` run-status sensor, `ping_kuma` and the `DAILY_SCHEDULE` constant.
- `src/fire_exposure/orchestration/resources.py`: removed `Alerts.kuma_push_url`. `Alerts.secrets()` now returns only the webhook URL.
- `src/fire_exposure/orchestration/definitions.py`: removed the push URL's `dg.EnvVar`. The Definitions object now registers one sensor, `run_failure_alert`.
- `.env.tpl`: removed the push URL. The file now holds exactly four `op://` references: `FIRMS_MAP_KEY`, `POSTGRES_PASSWORD`, `DISCORD_WEBHOOK_URL` and `FIRE_EXPOSURE_BIND_ADDR`.
- `deploy/compose.yaml`: removed the push URL variable.
- `tests/test_orchestration_checks.py`: removed the heartbeat tests.
- `tests/test_sp_catchup.py`: removed the env var from the test environment.
- `tests/test_deploy_config.py`: removed the env var, and now asserts the retired variable is absent from `.env.tpl` and `deploy/compose.yaml`. The test assembles the name from two strings so a repo-wide grep for the old tool stays empty.
- `docs/plans/2026-11-20-bushfire-exposure-design.md`: the heartbeat line and the open-items 1Password line carry a dated note that Kuma was dropped on 2026-11-22.
- `AGENTS.md`: the human steps no longer list a Kuma monitor.

## Why

- Jarrod decided on 2026-11-22, during st-66d1, not to use Uptime Kuma for fire-exposure, so no monitor exists. The heartbeat sensor, if turned on with the empty URL, would fail after every successful `daily_refresh` run.
- Kept: Discord failure alerts (`run_failure_alert`) and the systemd `OnFailure` unit. The `hotspot_freshness` check is also kept, but it runs only inside a `daily_assets` run and is non-blocking, so it shows in the Dagster UI and sends no alert.
- Rejected: leaving the code in place behind an empty-URL guard. Dead code and a dead secret field are a standing trap for the next person to turn the sensor on.
- The empty field in the fire-exposure 1Password item is not deleted by this story. It may be deleted only after a release without the variable in `.env.tpl` has shipped to luminosity, because the `.env.tpl` deployed now still resolves it. Shipping and the deletion are human steps.

## How to check

```
grep -rniE 'kuma' src tests deploy .env.tpl
```

Expected: prints nothing.

```
grep -o 'op://' .env.tpl | wc -l
```

Expected: `4`.

```
uv run pytest -q tests/test_orchestration_checks.py tests/test_deploy_config.py tests/test_sp_catchup.py
```

Expected: the tests pass. Db-marked tests need Colima running and `scripts/db-up` run first.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: ruff and mypy report nothing wrong.

```
scripts/scan-identity
```

Expected: prints only the known board lines from `stories/` and nothing else.

## Likely questions

- **Why remove it rather than leave it off?** An unused sensor and secret field still have to be read, tested and kept consistent. If someone later enables the sensor with the empty URL it fails after every good run. Deleting it removes that risk.
- **What still alerts on failure?** `run_failure_alert` posts to Discord when a run fails, and the systemd `OnFailure` unit fires `fire-exposure-alert@` for the timer-driven jobs.
- **What detects a missed daily run now?** Nothing alerts on it. Discord fires only when a run starts and fails. If no run starts, or the data goes stale, no alert is sent: `hotspot_freshness` (`asset_checks.py`) runs only inside a `daily_assets` run and is `blocking=False`, so it is visible only in the Dagster UI. This is a recorded trade-off. Suggested follow-up story: a sensor on `hotspot_freshness` failures, or a systemd-timer freshness probe that posts to Discord.
- **Why is the vault field still there?** The `.env.tpl` currently deployed on luminosity still resolves it, so deleting it first would break `op` resolution on the next restart. Delete it after a release without the variable has shipped.
- **Why does a test name the variable by a concatenated string?** The test checks the variable is gone from `.env.tpl` and `deploy/compose.yaml`. Writing the name whole would put the old tool's name back into `tests/`, and the grep in How to check would no longer print nothing.
- **Do the older walkthroughs (22, 24a, 24b, 36) still describe Kuma?** Yes. They record those stories as they were. This note supersedes them on that point.
