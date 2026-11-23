# 49 osm_monthly schedule

## What changed

- Schedule state on luminosity: `osm_monthly` went from STOPPED to RUNNING on 2026-11-23 at 17:41:14Z. Its cron is `41 3 3 * *` UTC and the next tick is 2026-12-03T03:41:00Z. The other schedules are unchanged: `daily_refresh` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED. Sensor `run_failure_alert` stays RUNNING.
- `docs/ops-log.md`: a new entry, 2026-11-23 osm_monthly schedule started, with the states before and after, the release, the run counts, the next tick and the risk findings.
- `docs/walkthroughs/49-osm-monthly-schedule.md`: this file.
- No source, test, compose or config change. Nothing was shipped. Luminosity still runs commit e8d95bb.

## Why

- Story st-b2da defined the schedules and left all of them STOPPED, so that `dagster dev` on a laptop never fetches. Story st-83f8 started only `daily_refresh` after the first full WA load. Without this story nothing starts `osm_monthly`, and the OSM buildings layer would never refresh.
- Alternative rejected: flip the default status of the schedule to RUNNING in code. That would make `dagster dev` on a laptop fetch OSM data, and it would need a ship.
- Alternative rejected: `dagster schedule start --start-all`. It would also start `sp_catchup` and `verify_dea_weekly`, which this story does not intend to start. Only `osm_monthly` was started.
- The run count was read before and after the start (752 both times) to show the start launched no run.

## How to check

The luminosity reads are read-only and need the `luminosity` ssh alias. The schedule and sensor lists run inside the Dagster daemon container; the next tick is read from the Dagster webserver.

- Schedule list: run `dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure` inside the Dagster daemon container on luminosity. Expect `osm_monthly` RUNNING, `daily_refresh` RUNNING, and `sp_catchup` and `verify_dea_weekly` STOPPED.
- Sensor list: run `dagster sensor list -w /opt/dagster/workspace.yaml -l fire_exposure` in the same container. Expect `run_failure_alert` RUNNING as the only sensor.
- Next tick: query the Dagster webserver GraphQL `scheduleOrError` field `futureTicks` for `osm_monthly` in repository location `fire_exposure`. Expect 2026-12-03T03:41:00Z (epoch seconds, read as UTC) until the tick has happened, then 2027-01-03T03:41:00Z.
- Local gates, with Colima running and `scripts/db-up` run:

```
scripts/scan-identity
uv run ruff check && uv run ruff format --check && uv run mypy
uv run pytest -q
```

`scripts/scan-identity` prints exactly 6 lines, all in board files under `stories/` (st-445e:54, st-6527:17 three times, st-6527:33 and st-a4a6:187). It prints none from `docs/`.

## Likely questions

- Why was nothing shipped, and what code will the first tick run? This story is an operation on the running instance and needs no code. The first tick runs the deployed commit e8d95bb, which lacks the st-deb5 fallback and skip, unless the owner ships main before 2026-12-03T03:41Z.
- What happens at the first tick? `osm_buildings_job` runs with `threshold_mb` 1500 and `yes` False. The threshold is a ceiling above the roughly 1 GB extract (977 MB), not an override of the download gate. It is the first Dagster execution of that job; the OSM load ran once by CLI on 2026-11-22.
- Why does `scripts/scan-identity` print 6 lines? They are a baseline in board files under `stories/`. Story st-6527 clears them, it is parked for Jarrod's choice, and this story does not touch `stories/`. No line comes from this story's files.
- What did the risk check find? The code container limit is 6 GiB with 225.9 MiB in use, the data volume has 2.2T available (70% used), and the OSM directories hold 16M raw and 947M interim. No run of `osm_buildings_job` exists yet. If the Geofabrik latest link points at an unserved file, as it did on 2026-11-22, the deployed code fails at the HEAD check. Nothing was fixed here.
- How do I stop the schedule? Run `dagster schedule stop osm_monthly -w /opt/dagster/workspace.yaml -l fire_exposure` in the Dagster daemon container on luminosity.
- Why compare the run count? The count was 752 (CANCELED 350, FAILURE 6, SUCCESS 396) before the start and 752 after, which shows the start itself launched no run. Only a tick launches one.
