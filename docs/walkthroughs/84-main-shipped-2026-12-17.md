# 84 Main shipped 2026-12-17

## What changed

No code changed in this story. Main had moved on from the deployed release, and this story shipped it. What is added to the repo:

- `docs/ops-log.md`: the entry `2026-12-17 Main shipped with migrations 7201 and 7301`, with the preflight, the compatibility check of the previous release, the ship, the health readings, the backup script install, the deviations and the acceptance criteria.
- `docs/walkthroughs/84-main-shipped-2026-12-17.md`: this file.
- `tests/test_main_shipped_records.py`: pins the entry, the Last exercised link in `docs/runbooks/ship.md` and this file.
- `docs/runbooks/ship.md`: its Last exercised paragraph now names this ship as the last real one.

What was shipped, on 2026-12-17 by the luminosity clock:

- `deploy/ship.sh` shipped main `e128a01f261564246f744187a01ea89b57fe6da0` once, after a clean `--dry-run` (exit code 0, 9 planned lines), from 08:22:05Z to 08:22:20Z. The previous release was `28d39d3f9b1651a29c4b8eb3ed4b2f8488849ece`.
- The ship applied two migrations: `7201_meta_append_only` (append-only triggers on `meta.fetch_log` and `meta.verify`) and `7301_first_reported_latest_views` (the views `mart.exposure_first_reported` and `mart.exposure_latest`). `meta.schema_migrations` went from 12 rows to 14.
- The stack was healthy at the new sha by 08:23:10Z, and `FIRE_EXPOSURE_GIT_SHA` in the code container equaled it. The Dagster location was LOADED, no run was in progress, and the run counts, schedules and sensors were unchanged.
- `deploy/backup/install.sh` ran once from the new release, because the ship changed `restore-test.sh` and `inventory.sql`. The installed copies equal the release copies, and the timers did not change.

## Why

- **A ship story.** Several stories had merged to main since the last ship, among them the `postal_areas.geojson` publish, the two migrations, the restore check and the live restore. A ship is an operation on luminosity, so it has its own story, readings and records.
- **Dry run first.** `deploy/ship.sh --dry-run` prints the commands and runs none of them. It checks the sha and the plan before anything changes on luminosity.
- **One-shot.** Each ops step ran once: one dry run, one ship, one install. Nothing was repeated to look better, and reviewers read the recorded readings and do not repeat a step.
- **The old release is safe to roll back to.** The code of 28d39d3 only inserts into `meta.fetch_log` and `meta.verify`, so the append-only triggers do not stop it. It does not use the two new views, and the views it does use keep the same columns. A rollback to 28d39d3 therefore runs correctly after the migrations, which stay applied. No rollback was needed.

## How to check

```
uv run pytest -q tests/test_main_shipped_records.py
```

Expected: every test passes, with no failures.

The db tests need the test server, so run `scripts/db-up` first for the full gates.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
scripts/scan-identity --history
```

Expected: the whole suite passes, ruff reports all checks passed and all files formatted, mypy reports no issues, and both scans print nothing.

The live checks are read-only and come from the Check it worked section of `docs/runbooks/ship.md`.

```
ssh luminosity 'readlink ~/projects/fire-exposure/current'
ssh luminosity 'systemctl --user show fire-exposure.service -p ActiveState -p NRestarts'
ssh luminosity 'docker exec fire-exposure-postgis-1 psql -U postgres -d exposure -XAtc "select version, name from meta.schema_migrations order by version"'
```

Expected: `current` points at `releases/e128a01f261564246f744187a01ea89b57fe6da0` or a later release, the service is active with NRestarts 0, and the migration list holds at least 14 rows including 7201 and 7301.

## Likely questions

- **Why are the migrations not undone by a rollback?** Migrations are forward-only. A rollback runs the old code against the new schema, which the compatibility check in the ops-log entry shows is safe for 28d39d3.
- **Does the rollback runbook allow a rollback to 28d39d3?** Its Before you start section says to stop if the database holds a migration that the target lacks. That stop rule will trigger for 28d39d3, because 7201 and 7301 are applied and 28d39d3 lacks them. The compatibility check in the ops-log entry is the evidence to proceed anyway: the old migrate function ignores applied versions that it lacks.
- **Was the public site checked for `postal_areas.geojson`?** Not here. No site run was started by hand, so that check waits for the first daily run after the ship and is a separate story.
- **Why was `deploy/backup/install.sh` run?** The backup scripts are installed under the user lib directory, not read from `current`, so a changed script needs one install from the new release (step 3 of the ship runbook). The restore test itself was not run.
- **How do I roll back?** Follow `docs/runbooks/rollback.md`. Its main path repoints `current` to the earlier release directory and restarts `fire-exposure.service`. Running `deploy/ship.sh` with the new id of the target commit is the alternative in step 4, and it also reinstalls the units. A rollback was not needed.
- **Where are the readings?** The scrubbed readings are in the story worktree's git directory, outside tracked files. The record is in `docs/ops-log.md`.
