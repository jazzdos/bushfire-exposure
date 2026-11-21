---
id: st-b2da
title: Define Dagster partitioned assets and the daily schedule
type: feature
epic: st-06c6
priority: P1
complexity: hard
depends_on: [st-f743, st-c9f1]
touches: [docs/walkthroughs/21-dagster.md, pyproject.toml, src/fire_exposure/orchestration/__init__.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/resources.py, src/fire_exposure/orchestration/steps.py, tests/test_orchestration.py, uv.lock]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

- `src/fire_exposure/orchestration/definitions.py`: `DailyPartitionsDefinition(start_date="2020-07-01", timezone="UTC")` so S27 can backfill the 2020-21 season. Partitioned assets `firms_raw`, `hotspots` and `exposure_daily` (exposure and history in one transaction); unpartitioned assets `abs_layers` and `osm_buildings`. Resources: DSN, Paths, MAP_KEY and HTTP opener. Secret values (MAP_KEY, DSN) are passed as `dagster.EnvVar("FIRMS_MAP_KEY")` and `dagster.EnvVar("FIRE_EXPOSURE_DSN")`, never as plain strings, because run config is visible in the webserver, which has no login. Each asset calls the same functions as the CLI; no SQL in the orchestration package.
- Schedule `daily_refresh` at 02:17 UTC yielding RunRequests for the 5 previous UTC dates (design section 5, rule 1). Monthly schedule for `osm_buildings` on the 3rd at 03:41 UTC.
- Every run is a partition run, so Dagster tags it `dagster/partition=<date>`; S24a limits concurrency on that tag. No custom date tag.
- Add `dagster`, `dagster-webserver` and `dagster-postgres` pinned in lockstep: `dagster` and `dagster-webserver` to one minor (`==1.N.*`) and `dagster-postgres` to the paired minor from the same Dagster release (`==0.M.*`); the walkthrough names the release. Upper bounds follow the accu-tracker duckdb 2.0 lesson.

## Acceptance Criteria

- [ ] `uv run dagster definitions validate -m fire_exposure.orchestration.definitions` exits 0.
- [ ] `materialize()` of `firms_raw`, `hotspots` and `exposure_daily` for the partition of the S06 NRT fixture's `acq_date`, with a fake opener serving that fixture and reference rows inserted directly (one Postal Area, one mesh block and one building within 1 km of the first fixture hotspot), leaves rows in `core.hotspot` and `mart.exposure_daily` (db test).
- [ ] With `FIRMS_MAP_KEY` and `FIRE_EXPOSURE_DSN` set to marker values, neither marker appears in the run's `run_config` or in any event log entry after that materialization (db test).
- [ ] Materializing the same partition twice leaves table checksums unchanged (db test).
- [ ] Evaluating `daily_refresh` at a fixed time gives RunRequests for exactly the 5 previous UTC dates, each with its `partition_key`.
- [ ] Each dagster package in `pyproject.toml` is pinned with `==X.Y.*`.
- [ ] A test asserts no file in `src/fire_exposure/orchestration/` contains `SELECT`, `INSERT` or `DELETE`.
- [ ] `docs/walkthroughs/21-dagster.md` exists with the four walkthrough headings.

## Implementation Plan

## st-b2da plan: Dagster partitioned assets and the daily schedule

All paths are relative to the worktree root `.worktrees/st-b2da`. The worktree is clean at the start. The story adds no migrations, the orchestration package holds no SQL, and build agents leave every change uncommitted.

### Verified facts (probed against dagster 1.13.31 in a throwaway venv outside the repo)

- **Release.** Dagster 1.13: dagster 1.13.31, dagster-webserver 1.13.31 and dagster-postgres 0.29.31. Library minor = core minor + 16. `uv add "dagster==1.13.*" "dagster-webserver==1.13.*" "dagster-postgres==0.29.*"` resolves cleanly, and uv keeps those specifiers.
- **mypy strict needs these generic forms:**
  - `dg.ConfigurableResource["ClassName"]`
  - `dg.MaterializeResult[None]`
  - `dg.ResourceParam[Opener | None]`, with `dg.ResourceDefinition.none_resource(description=...)` in production. A test can pass a plain callable in `resources` and Dagster wraps it.
- **EnvVar fields.** A `dg.EnvVar` assigned to a `str` resource field stays an EnvVar instance with `.env_var_name`. With EnvVar resources:
  - `result.dagster_run.run_config == {}`.
  - Marker values are absent from `dg.serialize_value(entry)` for every entry in `instance.all_logs(run_id)`.
- **Exception chains.** Dagster's error serialiser (dagster_shared/error.py) honours `__suppress_context__`:
  - `raise dg.Failure(description=scrubbed) from None` keeps the original message out of the event log.
  - A raw exception that carries a secret does leak it.
- **Schedule evaluation.**
  - `daily_refresh.evaluate_tick(dg.build_schedule_context(instance=dg.DagsterInstance.ephemeral(), scheduled_execution_time=..., repository_def=defs.get_repository_def()))` resolves the tags `dagster/partition`, `dagster/partition_set` and `dagster/schedule_name`.
  - Without `repository_def` it raises DagsterInvariantViolationError.
  - Schedules default to STOPPED.
- **Partitions.** `DAILY.get_first_partition_key() == "2020-07-01"` and `DAILY.timezone == "UTC"`. `get_last_partition_key(current_time=...)` raises TypeError, so do not use it.
- **Validate command.** `python -m dagster definitions validate -m <module>` exits 0 with the secret env vars unset. When DAGSTER_HOME is unset it creates `.tmp_dagster_home_*` in the cwd, so tests set both cwd and DAGSTER_HOME to tmp_path. It also prints a notice that `dg check defs` supersedes it.
- **Materialising a selection.** `dg.materialize(ALL_ASSETS, selection=[...], partition_key=..., resources=..., instance=dg.DagsterInstance.ephemeral())` works when the selected partitioned assets depend on unselected, unpartitioned ones.
- **Asset introspection.** `asset.partitions_def` and `asset.specs_by_key[asset.key].deps` (each dep has `.asset_key.to_user_string()`).
- **Schedule run config.** `dg.ScheduleDefinition(..., run_config=dg.RunConfig(ops={"osm_buildings": DownloadConfig(threshold_mb=1500.0)}))` evaluates to the run_config `{"ops": {"osm_buildings": {"config": {"yes": False, "threshold_mb": 1500.0}}}}`.
- **Local test database.** PostGIS 3.5 answers on port 55432 and Colima is running. ogr2ogr and osmium are installed.

### Repo facts

- **`cli/hotspots.py`.**
  - `_fetch` reads the module-global `OPENER`, which a Dagster resource cannot inject. firms_raw therefore repeats its loop body using the same public library calls.
  - `_load(conn, run, request, paths)` holds the CLI's newest-landed SQL lookup and calls `replace_slice`. The hotspots asset calls it directly so that orchestration holds no SQL.
  - The module is outside the touches. Its tests monkeypatch module globals, so it is not refactored.
- **`compute_exposure`.** It replaces mart.exposure_daily and appends history in one transaction. `append_history` adds nothing when the content hash is unchanged.
- **`replace_slice`.** It returns `unchanged` for the same sha256 and product, and leaves hotspot_slice run_id and loaded_at untouched.
- **ref_* CLI commands.** They create no meta.run rows, and the unpartitioned assets match that.
- **`runlog.start`.** Kinds are daily, backfill, verify and manual. `runlog.fail` sets status 'failed'.
- **`resolve_latest`.** Production must pass `opener=None`, which gives the no-redirect opener.

### Steps

1. **Batch 1: dependencies and pins.**
   - Run `uv add "dagster==1.13.*" "dagster-webserver==1.13.*" "dagster-postgres==0.29.*"`. This updates `pyproject.toml` and `uv.lock`.
   - Create `tests/test_orchestration.py` with `test_dagster_packages_pinned_to_paired_minor_series`. It proves AC6:
     - Each package is pinned `==X.Y.*`.
     - dagster and dagster-webserver share a minor.
     - The dagster-postgres minor is the dagster minor + 16.
     - The installed versions fall in those series, so the lock honours the pins.

2. **Batch 2: the orchestration package and its tests.**
   - `src/fire_exposure/orchestration/__init__.py`: a docstring only.
   - `src/fire_exposure/orchestration/resources.py`:
     - `Opener = Callable[..., Any]`.
     - `Database(dsn: str)` with `open_connection()`, which calls `db.connect`.
     - `FirmsKey(map_key: str)`.
     - `DataPaths(data_root: str | None = None, log_root: str | None = None)` with `get_paths()`, which falls back to `Paths.from_env()`.
   - `src/fire_exposure/orchestration/steps.py`:
     - `AREA_KEY = "wa"`.
     - `run_kind(tags)` gives backfill when `dagster/backfill` is present, daily when `dagster/schedule_name` is present, and manual otherwise.
     - `scrub(text, secrets)` and `dsn_secrets(dsn)`. The latter returns the DSN plus its password, if the DSN has one.
     - The `failures_scrubbed(secrets)` context manager turns any exception into `dg.Failure(description=<scrubbed>) from None`.
     - The `tracked_run(conn, *, kind, day, dagster_run_id)` context manager does `runlog.start`, sets `counts["dagster_run_id"]`, then calls finish, or calls fail (suppressed) and re-raises.
     - `fetch_firms`, which mirrors `cli.hotspots._fetch` with an injected opener.
     - `load_hotspots`, which calls `cli.hotspots._load` with a Request.
     - `compute_daily`, which runs `runlog.step(run, "exposure")` around `compute_exposure(..., profile=DEFAULT_PROFILE)`.
     - `budget_gate(urls, *, opener, yes, threshold_mb)`. It raises Failure "refusing to download" before any GET.
     - `refresh_abs` and `refresh_osm`, which mirror the ref fetch and load CLI commands.
   - `src/fire_exposure/orchestration/definitions.py`:
     - `DAILY = dg.DailyPartitionsDefinition(start_date="2020-07-01", timezone="UTC")` and the `DownloadConfig(dg.Config)` class.
     - Unpartitioned assets `abs_layers` and `osm_buildings`.
     - Partitioned assets `firms_raw`, `hotspots` (deps firms_raw) and `exposure_daily` (deps hotspots, abs_layers and osm_buildings).
     - `ALL_ASSETS`.
     - Jobs `daily_assets` and `osm_buildings_job`.
     - Schedule `daily_refresh` (cron `17 2 * * *`, UTC). It yields 5 RunRequests for the previous UTC dates, each with `partition_key` and `run_key=f"{key}@{tick_date}"`, and no custom tags.
     - Schedule `osm_monthly` (cron `41 3 3 * *`, UTC) with run_config `threshold_mb=1500`.
     - `RESOURCES` with `Database(dsn=dg.EnvVar("FIRE_EXPOSURE_DSN"))`, `FirmsKey(map_key=dg.EnvVar("FIRMS_MAP_KEY"))`, `DataPaths()` and a none_resource opener.
     - `defs = dg.Definitions(...)`.
   - Tests appended to `tests/test_orchestration.py`:
     - **Validate subprocess.** Exits 0 with the secret env vars removed (AC1).
     - **Secret resources.** They are EnvVar instances, never strings (spec).
     - **Partitions and asset graph.** Start date, timezone, which assets are partitioned, and deps (spec).
     - **`daily_refresh` ticks.**
       - At 2026-11-21 02:17 UTC the tick gives exactly 2026-11-16 to 2026-11-20. Each request's `dagster/partition` tag equals its partition_key, and every tag key is in the `dagster/` namespace (AC5).
       - A tick at 00:05 +08:00 resolves to UTC dates, proving UTC rather than local time.
     - **Crons, timezones and `osm_monthly` run_config.** The run_config holds no secret.
     - **`run_kind` mapping.**
     - **`scrub` and `dsn_secrets`.**
     - **`failures_scrubbed` inside a throwaway asset.** The marker is absent from the event log and `***` is present.
     - **`abs_layers` budget refusal.** Over the threshold it refuses with zero GET calls.
     - **No-SQL scan (AC7).** No file under `src/fire_exposure/orchestration/` contains uppercase SELECT, INSERT or DELETE as a word. `__pycache__` is skipped.
     - **db: materialize (AC2).** firms_raw, hotspots and exposure_daily for partition 2026-11-18, the acq_date of the S06 NRT fixture.
       - Inputs are a fake FIRMS opener and reference rows inserted directly: one Postal Area, one mesh block, and a building 300 m from the first fixture hotspot in EPSG:9473.
       - core.hotspot ends with 20 rows, and mart.exposure_daily has a (POA, 1000 m) row with buildings_exposed = 1.
     - **db: secret markers (AC3).**
       - The env vars are set to markers. The DSN marker is `application_name=fxdsnmarker_<hex>` added via `psycopg.conninfo.make_conninfo`, so the DSN still connects. The MAP_KEY marker is reached only by the fake opener, which asserts that it sees it.
       - Neither marker appears in `run_config`, in any serialised event log entry, or in the serialised run.
       - Three meta.run rows carry the Dagster run id, which proves the marked DSN was used.
     - **db: rerun (AC4).** Materialising the same partition twice leaves per-table checksums unchanged.
       - Tables checked: core.hotspot, core.hotspot_slice, mart.exposure_daily, mart.exposure_computed, mart.exposure_history and mart.exposure_history_version, each as count plus md5 of the rows ordered by text.
       - meta.run and meta.fetch_log are excluded because every run appends to them by design. The raw landing tree is excluded for the same reason.
       - The test also asserts meta.run grew by 3, which proves the second run ran, and that the second hotspots step recorded `unchanged`.
     - **db: failure path.** exposure_daily with no loaded building version fails the Dagster run and leaves a meta.run row with status failed and failed_step exposure.

3. **Batch 3: walkthrough.**
   - `docs/walkthroughs/21-dagster.md`: title `# 21 Dagster`, then H2s What changed, Why, How to check and Likely questions, in order, with no em dashes. It names the release with the exact locked versions and justifies:
     - the private `_load` import;
     - the repeated fetch loop;
     - the DSN marker approach;
     - the meta.* exclusion;
     - the run_key with the tick date;
     - schedules STOPPED by default;
     - the 1500 MB monthly ceiling instead of yes=True;
     - the case-sensitive SQL scan;
     - no IO manager;
     - how run kinds are mapped.
   - Append `test_walkthrough_has_required_headings_in_order` (AC8). It also asserts that the walkthrough mentions the installed dagster and dagster-postgres versions.

### Why three batches

Each batch needs the previous one:
- Batch 2 imports dagster, which batch 1 installs.
- Batch 3 documents the resolved versions and the batch 2 design, and records real command output.
- All three edit `tests/test_orchestration.py`, so they cannot run in parallel.

### Gates (every batch)

- `scripts/db-up`, then `uv run pytest -q`.
- `uv run ruff check && uv run ruff format --check && uv run mypy`.
- `scripts/scan-identity` prints nothing.

### Constraints

- No network in tests.
- No real MAP_KEY anywhere.
- No absolute home paths, personal emails, LAN or tailnet IPs, or ssh usernames in tracked files.
- No edits outside the touches.
- Leave the changes uncommitted.

## Implementation Notes

- 2026-11-21T10:53:37.186Z: Orchestrator amendment to batch 3: the walkthrough test asserts the installed dagster and dagster-postgres minor series (1.13, 0.29) rather than exact patch versions, so a patch upgrade inside the pins does not break it.
- 2026-11-21T11:24:20.131Z: Build-flow blocked at batch 3 on one review finding: the walkthrough named a nonexistent S24 for starting the schedules. Resolved by the orchestrator: S25 (st-83f8) already turns on daily_refresh; filed st-e5b7 to turn on osm_monthly; walkthrough line corrected. Batch 2 deviations accepted: define_asset_job drops partitions_def (deprecated and inferred in Dagster 1.13); refresh_abs and refresh_osm also return the budget report for logging. Locked versions: dagster 1.13.31, dagster-webserver 1.13.31, dagster-postgres 0.29.31.

## Questions
