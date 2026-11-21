# 22 Alerts

## What changed

Seven Dagster asset checks, a failure alert and a heartbeat ping are added.

New files:

- `src/fire_exposure/orchestration/asset_checks.py` defines the asset checks.
- `src/fire_exposure/orchestration/alerts.py` defines the two sensors.
- `src/fire_exposure/freshness.py` holds the freshness query. It sits outside `orchestration/` because that directory holds no SQL.
- `tests/test_orchestration_checks.py` tests all of it.
- `docs/walkthroughs/22-alerts.md` is this note.

Changed files: `definitions.py` registers the checks and sensors, and `resources.py` gains the `Alerts` resource.

The asset checks, one per check in `checks.toml` plus one for freshness:

| Check | Asset | Blocking |
| --- | --- | --- |
| `srid_not_9473` | `hotspots` | yes |
| `nrt_slice_after_sp_fetch` | `hotspots` | no |
| `hotspot_count_above_p99` | `hotspots` | no |
| `hotspot_freshness` | `hotspots` | no |
| `buildings_exposed_above_poa_buildings` | `exposure_daily` | yes |
| `exposure_change_vs_previous_date` | `exposure_daily` | no |
| `low_buildings_per_dwelling` | `exposure_daily` | no |

Each check is partitioned by day, takes its name and description from `checks.toml`, and runs the same SQL as `fire-exposure check`. Blocking checks report ERROR when they fail and stop the downstream assets of that run. Advisory checks report WARN and never fail a run. The daily job selects the checks together with its assets.

`hotspot_freshness` fails when the newest `acquired_at` in `core.hotspot` is 36 hours old or more, or when the table is empty. It reports the newest time, the age in hours and the limit as metadata.

Two sensors, both shipped stopped like the schedules, so M4 turns them on:

- `run_failure_alert` posts one Discord message for each failed run of any job. The message names the job, the partition, the failed steps and the run id. It carries no error text.
- `kuma_heartbeat` sends one GET to the Kuma push URL after each successful run tagged as coming from the `daily_refresh` schedule. That schedule requests five partitions per tick, so a tick sends up to five pings.

Both URLs are read through `dg.EnvVar` (`DISCORD_WEBHOOK_URL` and `KUMA_PUSH_URL`). They never appear in run config. Requests run under the `SecretFilter` and the failure scrubber, so a connection error that quotes the URL is masked. Both variables must be in the daemon's environment.

## Why

- Blocking checks stop bad data before it feeds the mart. A geometry outside EPSG:9473 or more exposed buildings than a postcode holds would otherwise flow into `exposure_daily` and its history.
- Freshness is not blocking. It looks at the newest hotspot overall, not at the partition being run. A blocking freshness check would hold back `exposure_daily` on every backfill of an old partition. It still fails with ERROR so it shows red in the UI. A quiet winter with no detections can fail it without any fault in the pipeline.
- The failure alert leaves out error text because error text can carry paths or other detail. The run id is enough to open the run in the webserver.
- The heartbeat is the dead-man's switch. Discord tells you a run failed, and Kuma tells you nothing ran. Kuma expects a ping every 36 hours, and human step H3 creates that monitor.
- The URLs go through `dg.EnvVar` so the login-less webserver never shows them in run config.

## How to check

Run from the repository root with Colima running and `scripts/db-up` done.

```text
uv run pytest -q tests/test_orchestration_checks.py
```

Expected: all tests pass. The database tests cover the blocking stop (a bad geometry table stops `exposure_daily`), the happy path with all seven evaluations, and the secret scan over run config, event log, serialized run and captured logs.

```text
uv run pytest -q
```

```text
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: every command exits 0.

## Likely questions

**Why is freshness not blocking?** Blocking would make `exposure_daily` fail for any old partition, because the check compares the newest hotspot with the clock and not with the partition. The ERROR severity keeps it visible.

**Why do advisory checks never fail a run?** They report WARN and do not block. They flag odd data for a person to look at. A failed run would trigger the Discord alert and hold back the mart for something that may be real.

**What happens if Discord is down?** The sensor tick shows FAILURE in the Dagster UI, and the alert for that run is not resent. Dagster 1.13 advances the run-status cursor even when the sensor code raises, so a dropped alert stays dropped. The error text has the webhook URL masked, so the log and the UI show asterisks in its place. The backstops are the Kuma heartbeat and the systemd `OnFailure` unit, which do not depend on Discord.

**Why is Kuma pinged only for scheduled runs?** A manual or backfill run says nothing about whether the schedule is alive. The heartbeat has to follow the `daily_refresh` schedule alone, or a person could keep the monitor green by hand.
