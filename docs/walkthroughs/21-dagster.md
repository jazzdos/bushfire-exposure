# 21 Dagster

## What changed

- `src/fire_exposure/orchestration/` (new) is the Dagster layer.
  - `__init__.py` marks the package.
  - `resources.py` holds the resources: `Database` (the DSN, read from `FIRE_EXPOSURE_DSN` as `dg.EnvVar`), `FirmsKey` (the FIRMS MAP_KEY, read from `FIRMS_MAP_KEY` as `dg.EnvVar`), `DataPaths` (the data directories) and `opener`, a resource that is `None` unless a test supplies a fake.
  - `steps.py` holds the plain functions the assets call. They wrap the library functions for the FIRMS fetch, the hotspot load, the ABS and OSM refreshes and the exposure computation, plus `tracked_run` (the `meta.run` row), `run_kind`, `scrub` and `failures_scrubbed`.
  - `definitions.py` declares the assets, jobs and schedules, and the `Definitions` object that `dagster` loads.
- Five assets.
  - `abs_layers` and `osm_buildings` are unpartitioned. Each takes a `DownloadConfig` with `yes` and `threshold_mb`, so the byte estimate gate of the CLI still applies.
  - `firms_raw`, `hotspots` and `exposure_daily` are daily-partitioned from 2020-07-01 UTC. `hotspots` depends on `firms_raw`. `exposure_daily` depends on `hotspots`, `abs_layers` and `osm_buildings`.
- Two jobs: `daily_assets` (`firms_raw`, `hotspots` and `exposure_daily`) and `osm_buildings_job` (`osm_buildings`).
- Two schedules, both shipped stopped.
  - `daily_refresh` runs at 02:17 UTC and yields one partition `RunRequest` for each of the 5 previous UTC dates, oldest first, so late data is picked up.
  - `osm_monthly` runs on the 3rd of each month at 03:41 UTC and runs `osm_buildings_job` with a 1500 MB threshold.
- The release is Dagster 1.13. `uv.lock` locks `dagster` 1.13.31, `dagster-webserver` 1.13.31 and `dagster-postgres` 0.29.31. `pyproject.toml` pins them as `dagster==1.13.*`, `dagster-webserver==1.13.*` and `dagster-postgres==0.29.*`.
  - The wildcard is the upper bound. It stops a minor release from arriving unplanned, after the accu-tracker duckdb 2.0 lesson.
  - The Dagster libraries pair as core minor + 16, so core 1.13 goes with the 0.29 libraries.
- `tests/test_orchestration.py` (new) holds the tests, including `test_walkthrough_has_required_headings_in_order`: this note has the four headings in order, no em dash, and names the locked Dagster and dagster-postgres series.

## Why

- Dagster is a thin layer over the library functions (ADR 0001). The assets call the same functions as the CLI, and the CLI stays the primary interface. Nothing in the pipeline needs Dagster to run.
- Secrets go in as `dg.EnvVar`, so the values are read at run time and never enter run config. The webserver has no login and displays run config, so a plain-string config value would be readable there. Plain-string config was rejected for that reason.
- Assets link by `deps`, not by IO managers. PostgreSQL is the source of truth, and each step reads what the earlier step wrote to the database, so there are no values to pass between assets.
- Every run is a partition run, so the `dagster/partition` tag is the only date tag. A custom date tag was rejected because it would duplicate `dagster/partition` and could disagree with it.
- An Airflow-style DAG of CLI subprocesses was rejected. The assets call library functions directly, so there is no shell, no argument quoting, and no secret on a command line.
- `failures_scrubbed` raises `dg.Failure` with `from None`, with secrets masked in the message. Dagster serialises exception chains unless the context is suppressed, and the chain could carry a DSN or key into the event log.

## How to check

Colima must be running. `scripts/db-up` is safe to repeat.

```
scripts/db-up
```

Expected: no output, exit 0.

```
uv run dagster definitions validate -m fire_exposure.orchestration.definitions
```

Expected: exit 0, a `SupersessionWarning` saying the command is superseded and `dg check defs` is preferred, and these summary lines:

```
Validation successful for code location fire_exposure.orchestration.definitions.
All code locations passed validation.
```

```
uv run pytest -q tests/test_orchestration.py
```

Expected summary line:

```
16 passed
```

```
grep -n dagster pyproject.toml
```

Expected:

```
7:    "dagster==1.13.*",
8:    "dagster-postgres==0.29.*",
9:    "dagster-webserver==1.13.*",
```

Optional: serve the UI.

```
uv run dagster dev -m fire_exposure.orchestration.definitions
```

Expected: the UI is served on localhost, and `daily_refresh` and `osm_monthly` both show as stopped. Materializing an asset needs `FIRE_EXPOSURE_DSN` and `FIRMS_MAP_KEY` in the environment. Set them in the shell or a secret manager, never on the command line.

```
scripts/scan-identity
```

Expected: no output, exit 0.

## Likely questions

- Why does the `hotspots` asset import the private `cli.hotspots._load`? It reuses the exact load path of the CLI, including its newest-landed lookup, so the orchestration package holds no SQL. Refactoring the CLI module was outside the story's touches and would break its monkeypatch-based tests.
- Why does `firms_raw` repeat the fetch loop? `cli.hotspots._fetch` reads a module-level opener that a resource cannot inject. The loop calls the same public library functions.
- How does the marker test prove the DSN stays out of the logs? The DSN marker is an `application_name` connection parameter, so the DSN still connects and authentication is unaffected. The MAP_KEY marker reaches only the fake opener. Both markers are checked against the run config, every serialised event and the serialised run.
- Why are `meta.run` and `meta.fetch_log` left out of the rerun checksum? Each run appends to them by design. The checksummed tables are `core.hotspot`, `core.hotspot_slice`, `mart.exposure_daily`, `mart.exposure_computed`, `mart.exposure_history` and `mart.exposure_history_version`.
- Why does the `run_key` include the tick date? Without it, the next day's tick would be deduped against the same partition key and the lookback dates would never rerun.
- Why are the schedules stopped by default? So `dagster dev` on lux never fetches. On luminosity, S25 (st-83f8) turns on `daily_refresh` after the first full WA load, and st-e5b7 turns on `osm_monthly` after that first OSM load.
- Why does `osm_monthly` use a 1500 MB ceiling rather than `yes=True`? The extract of roughly 1 GB proceeds, and a jump in size still refuses after the byte estimate.
- Why is the SQL scan case-sensitive? Dagster's `selection=` and the English words would otherwise match.
- How are `meta.run` kinds chosen? A `dagster/backfill` tag gives `backfill`, a `dagster/schedule_name` tag gives `daily`, and anything else gives `manual`.
- Why use `failures_scrubbed` with `raise ... from None`? Dagster serialises exception chains unless the context is suppressed.
