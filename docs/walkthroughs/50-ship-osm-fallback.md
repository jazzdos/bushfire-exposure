# 50 Ship the OSM fallback

## What changed

- Release on luminosity: main commit d6e082b (`d6e082b9440b2154df65beaea72d49f9d61b0503`) was shipped with `deploy/ship.sh` on 2026-11-28, start 05:10:01Z, end 05:11:53Z, exit code 0. The previous release was e8d95bb (`e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8`). Main now includes the st-deb5 OSM fallback and skip (`osm.resolve_served`, `osm.skip_reason`) and the st-3b92 check thresholds. There were no migrations to apply.
- After the ship PostgreSQL ran crash recovery for about 19 minutes, so the stack was down from about 05:11:53Z to 05:31:25Z. Afterwards every check passed: the code container, the Dagster webserver and the Dagster daemon run the image for the sha, PostGIS is healthy, the code location loads and migrations pending is 0.
- Schedule and sensor state is unchanged: `daily_refresh`, `osm_monthly` and `run_failure_alert` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED.
- `docs/ops-log.md`: a new entry, 2026-11-28 Shipped main for the OSM fallback, with the clock readings, the checks, the recovery and the acceptance criteria.
- `docs/walkthroughs/50-ship-osm-fallback.md`: this file.
- No source, SQL, test or migration change. The story branch adds only these two docs files.

## Why

- The first `osm_monthly` tick is due at 2026-12-03T03:41Z and runs whatever release is deployed then. The deployed e8d95bb lacked the st-deb5 fallback and skip. If the Geofabrik latest link points at an unserved file, as it did on 2026-11-22 (HTTP 404), the old code fails at the HEAD check.
- Alternative rejected: wait for the tick and fix after. The first tick would fail and the OSM layer would stay stale until the next month.
- Alternative rejected: ship the story branch. The branch is not on `main`, and `deploy/ship.sh` refuses a commit that is not on `main`.
- Alternative rejected: ship during the quiet window (02:10Z to 04:00Z). The window is kept free for the daily refresh, and a restart there could collide with it. The ship ran at 05:10Z with no Dagster run in progress.

## How to check

The luminosity reads are read-only and need the `luminosity` ssh alias. The schedule and sensor lists run inside the Dagster daemon container; the next tick is read from the Dagster webserver.

- Current release: read the target of the `current` link in the fire-exposure project directory on luminosity. Expect `releases/d6e082b9440b2154df65beaea72d49f9d61b0503`.
- Images: list the running containers with their image tags. The code container, the Dagster webserver and the Dagster daemon show `fire-exposure:d6e082b9440b2154df65beaea72d49f9d61b0503`, and PostGIS shows healthy.
- Schedule list: run `dagster schedule list -w /opt/dagster/workspace.yaml -l fire_exposure` inside the Dagster daemon container. Expect `daily_refresh` and `osm_monthly` RUNNING, `sp_catchup` and `verify_dea_weekly` STOPPED.
- Sensor list: run `dagster sensor list -w /opt/dagster/workspace.yaml -l fire_exposure` in the same container. Expect `run_failure_alert` RUNNING as the only sensor.
- Next tick: query the Dagster webserver GraphQL `scheduleOrError` field `futureTicks` for `osm_monthly` in repository location `fire_exposure`. Expect 2026-12-03T03:41:00Z (epoch seconds, read as UTC), then 2027-01-03T03:41:00Z.
- Local gates, with Colima running and `scripts/db-up` run:

```
scripts/scan-identity
uv run ruff check && uv run ruff format --check && uv run mypy
uv run pytest -q
```

`scripts/scan-identity` prints exactly 6 lines, all in board files under `stories/` (st-445e:54, st-6527:17 three times, st-6527:33 and st-a4a6:187). It prints none from `docs/`.

## Likely questions

- Why ship from main and not from the story branch? `deploy/ship.sh` takes a sha that is a commit on `main`, and the release should be a reviewed, merged state. This story changes only docs, so the shipped code is the same as main at d6e082b.
- Why the quiet window and the no-run rule? A ship restarts the whole stack, and a restart during a run cancels it. The daily refresh runs at 02:17Z, so the ship avoids 02:10Z to 04:00Z, and it only starts when the Dagster runs list shows none in progress (it showed 0).
- Why did the stack take about 19 minutes to come back? The migrate step recreated the PostGIS container, and the restart then cut its fast shutdown off mid-checkpoint, so PostgreSQL did crash recovery and a slow fsync of a data directory of about 530 MB. Nothing was lost and no manual step was taken. A future ship may do the same until follow-up story st-1551 lands; it covers a PostGIS stop grace period in `deploy/compose.yaml` kept under `TimeoutStopSec=120`, `--no-deps` on the migrate step, or a PostGIS health wait in `deploy/ship.sh`. None is changed here, and st-845d's ship will hit the same restart if st-1551 is not done first.
- Why is st-845d excluded? It was not part of main at d6e082b and it is not waiting on this ship. It needs its own later ship.
- How do I roll back? Run `deploy/ship.sh e8d95bbe1883ee8d56f5e0a4d82e82fab1b736d8` (the previous sha). The release directory for e8d95bb is kept on the host. Do it outside 02:10Z to 04:00Z with no Dagster run in progress, and expect another restart.
- Why does `scripts/scan-identity` print 6 lines? They are a baseline in board files under `stories/`. Story st-6527 clears them, it is parked for Jarrod's choice, and this story adds no line. None come from `docs/`.
