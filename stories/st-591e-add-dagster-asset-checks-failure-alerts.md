---
id: st-591e
title: "Add Dagster asset checks, failure alerts and the heartbeat"
type: feature
epic: st-06c6
priority: P1
depends_on: [st-47d3, st-b2da]
touches: [docs/walkthroughs/22-alerts.md, src/fire_exposure/freshness.py, src/fire_exposure/orchestration/alerts.py, src/fire_exposure/orchestration/asset_checks.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/resources.py, tests/test_orchestration_checks.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 7 (Data checks; Alerting and logs).

- Asset checks on `hotspots` and `exposure_daily` that run the S19 SQL checks; blocking checks use `blocking=True` so downstream assets do not materialize.
- Freshness check: the newest `core.hotspot.acquired_at` is under 36 hours old.
- Run-failure sensor posting to `DISCORD_WEBHOOK_URL` (job, partition, failed step).
- After each successful `daily_refresh` run, a GET to `KUMA_PUSH_URL` (the monitor itself is human step H3, 36-hour heartbeat).
- Both URLs are secrets: read through `dagster.EnvVar`, never put in run config, and registered with `SecretFilter`.

## Acceptance Criteria

- [ ] A failing blocking check stops the downstream asset in a `materialize()` test (db test).
- [ ] Given a fake failed run, the sensor posts one message to a fake webhook containing the job name and partition.
- [ ] A successful run calls the fake Kuma URL once and a failed run does not.
- [ ] The freshness check fails when the newest hotspot is 37 hours old and passes at 35 (db test).
- [ ] Neither URL appears in captured logs, in the run's `run_config` or in any event log entry (db test).
- [ ] `docs/walkthroughs/22-alerts.md` exists with the four walkthrough headings.

## Implementation Plan

# Plan for st-591e: Dagster asset checks, failure alerts and the heartbeat

All paths are relative to the story worktree `.worktrees/st-591e`. Verified against the code: st-b2da (`orchestration/definitions.py`, `resources.py`, `steps.py`) and st-47d3 (`src/fire_exposure/checks.py`, `checks.toml`, `sql/checks/*.sql`) are both merged. Dagster is 1.13.31. A probe on that version confirmed the four behaviours the plan relies on:
- `@dg.asset_check(asset=..., blocking=True, partitions_def=DAILY)` runs in a partitioned run, and `context.partition_key` is set.
- `dg.materialize()` accepts check definitions in its `assets` list.
- A failing ERROR-severity blocking check fails its step, so the downstream asset never materializes and the run fails.
- `define_asset_job` selections pick up the checks of the selected assets automatically.
- A check-only selection (`AssetSelection.checks(...)`) cannot be run with a `partition_key`, so the freshness boundary is tested at library level, not through a run.

## Touches
In-list:
- `src/fire_exposure/orchestration/resources.py` (edit: add the `Alerts` resource)
- `src/fire_exposure/orchestration/alerts.py` (new: sender helpers and the two sensors)
- `src/fire_exposure/orchestration/asset_checks.py` (new: asset checks)
- `src/fire_exposure/orchestration/definitions.py` (edit: wire checks, sensors and the alerts resource)
- `tests/test_orchestration_checks.py` (new)
- `docs/walkthroughs/22-alerts.md` (new)

Named extension outside the list (the freshness query needs SQL, and `tests/test_orchestration.py` forbids uppercase SQL in `orchestration/`):
- `src/fire_exposure/freshness.py` (new library module holding the one freshness query)

Not touched: `tests/test_orchestration.py`, `checks.toml` and `sql/checks/` (adding a check there would break `tests/test_checks.py`'s exact EXPECTED set). Rule for every file under `orchestration/`: no uppercase `SELECT`, `INSERT` or `DELETE` anywhere, including comments and docstrings.

## Design decisions
- **Check mapping, in `asset_checks.py`.** One `@dg.asset_check` per S19 check, generated from `fire_exposure.checks.load_checks()` by an explicit name-to-asset map. Every check is partitioned with `DAILY` and runs `checks.run_check(conn, check, date.fromisoformat(context.partition_key))`.
  - `hotspots` gets `srid_not_9473` (blocking), `nrt_slice_after_sp_fetch` (advisory) and `hotspot_count_above_p99` (advisory).
  - `exposure_daily` gets `buildings_exposed_above_poa_buildings` (blocking), `exposure_change_vs_previous_date` (advisory) and `low_buildings_per_dwelling` (advisory).
  - An unmapped declared check raises at import, so a later story cannot silently skip one.
  - Blocking checks use `blocking=True` and ERROR severity. Advisory checks use `blocking=False` and WARN severity, so a failure never fails the run.
  - Results carry `row_count` plus at most 10 violating rows as JSON metadata. Values are stringified with `default=str`, because rows hold dates and Decimals.
  - The body runs under `steps.failures_scrubbed(steps.dsn_secrets(database.dsn))`.
- **Freshness check.** New `src/fire_exposure/freshness.py` provides `FRESHNESS_LIMIT = timedelta(hours=36)` and `newest_hotspot(conn) -> datetime | None`, which runs a query for `max(acquired_at)` from `core.hotspot`. It also provides `check_freshness(conn, now) -> FreshnessResult(newest, age, limit, fresh)`, where `fresh` means age strictly less than 36 hours. A missing newest value means not fresh. The asset check `hotspot_freshness` is on `hotspots` and calls it with `datetime.now(UTC)`.
  - It is ERROR severity and `blocking=False`. A blocking freshness check would block `exposure_daily` on every backfill of an old partition, because freshness looks at the newest hotspot overall.
  - The walkthrough notes that a quiet winter can fail it without a pipeline fault.
- **Alerts resource.** `Alerts(dg.ConfigurableResource)` in `resources.py` has `webhook_url: str` and `kuma_push_url: str`. `RESOURCES["alerts"]` uses `dg.EnvVar("DISCORD_WEBHOOK_URL")` and `dg.EnvVar("KUMA_PUSH_URL")`. It provides a `secrets()` helper. Only the sensors require it, so jobs and `dagster definitions validate` run without those env vars (the existing pattern for the other two EnvVars).
- **Sender and sensors, in `alerts.py`.**
  - The existing `opener` resource is reused. `None` means `urllib.request.urlopen`. It is always called as `opener(urllib.request.Request(...), timeout=10)` and used as a context manager.
  - The webhook is a POST with a JSON body `{"content": text}`, `Content-Type: application/json` and a fixed `User-Agent`, because Discord blocks the default Python user agent. Text is capped at 1900 characters.
  - The heartbeat is a GET of `kuma_push_url` as given.
  - Failures are wrapped in `steps.failures_scrubbed(alerts.secrets())`. Logging goes through the module logger only, with a `SecretFilter` from `fire_exposure.http` attached for the duration of each send. The URLs are never passed to `context.log`.
  - `run_failure_alert` is a `dg.run_failure_sensor`. Its message names the job, the `dagster/partition` tag value and the failed step keys from `context.get_step_failure_events()`, plus the run id. It includes no error text.
  - `kuma_heartbeat` is a `dg.run_status_sensor(run_status=SUCCESS)`. It acts only when the run's `dagster/schedule_name` tag equals `DAILY_SCHEDULE = "daily_refresh"` and the run status is SUCCESS.
  - Both sensors use the default STOPPED status, like the schedules. M4 turns them on.
  - A failed post or ping raises a scrubbed `dg.Failure`, so the tick errors and is retried instead of silently dropping the alert.
- **Wiring in `definitions.py`.** Add `asset_checks=ALL_CHECKS`, `sensors=[run_failure_alert, kuma_heartbeat]` and `RESOURCES["alerts"]`. `ALL_ASSETS` stays unchanged, so existing tests are unaffected.

## Steps and what each test proves
1. **`freshness.py` and its test.** A db test inserts hotspots via `exposure_helpers` (or SQL in the test) at `now - 37h` and `now - 35h` and calls `check_freshness(conn, now)`. It proves the AC "fails at 37h, passes at 35h". An empty table gives not fresh. Exactly 36h gives not fresh (strictly under).
2. **`Alerts` resource and `alerts.py`, with non-db tests.** A fake opener records Requests. A tiny partitioned stub asset and a job named `daily_assets` provide real runs: one succeeding and one raising, both run through `Definitions.resolve_job_def(...).execute_in_process(partition_key=..., tags=..., instance=ephemeral, raise_on_error=False)`.
   - The failure test proves exactly one POST to the webhook URL, whose JSON body contains `daily_assets`, the partition key and the failed step key.
   - The success test, with a tag, proves exactly one GET to the Kuma URL.
   - A failed run produces zero Kuma calls, and the heartbeat's status guard is covered by calling it with the failed run's context.
   - A success run without the schedule tag produces no ping.
   - A failing opener whose exception text contains the URL proves the raised `dg.Failure` and the captured log text show `***`, not the URL.
   - `DAILY_SCHEDULE` equals `definitions.daily_refresh.name`.
   - `RESOURCES["alerts"]` fields are `dg.EnvVar` with the right names.
   - A second scan (in addition to the existing one) confirms no uppercase SQL words in `orchestration/`.
3. **`asset_checks.py` and wiring, with a structural test.** Every name from `load_checks()` is covered exactly once. Blocking in the toml means `blocking=True` on the check. Each check targets the intended asset key. The `hotspot_freshness` check exists and is non-blocking. `dagster definitions validate` still exits 0, which the existing test covers and must keep passing. `daily_job` resolves with its checks.
4. **db tests, reusing the `orch` and `bare` fixtures from `tests/test_orchestration.py` by importing them (and `FakeFirms`, `Orch`, `DAY`, `FIXTURE`).**
   - **Blocking stop:** create `core.bad_geom` with a `geometry(Point, 4326)` column and run `[*ALL_ASSETS, *ALL_CHECKS]` over `firms_raw`, `hotspots`, `exposure_daily` and the checks, with `raise_on_error=False`. The run fails, `hotspots` materialized, the `srid_not_9473` evaluation failed with ERROR severity, and `exposure_daily` has no materialization.
   - **Happy path:** the same chain without the bad table succeeds and records an evaluation for all 7 checks.
   - **Secrets:** run the chain with the real EnvVar resources and `DISCORD_WEBHOOK_URL` and `KUMA_PUSH_URL` set to unique markers through monkeypatch, with the run tagged `dagster/schedule_name=daily_refresh`. Run the heartbeat sensor against the real success event with a fake opener, and the failure sensor against a failing run, with caplog capturing. Neither marker appears in `json.dumps(run_config)`, in any `serialize_value(event)` of `instance.all_logs(run_id)`, in the serialized run, or in `caplog.text`. The fake Kuma saw the marker URL once.
5. **Walkthrough `docs/walkthroughs/22-alerts.md`,** with title `# 22 Alerts` and H2 headings What changed, Why, How to check, Likely questions, in that order. It has no em dashes and no absolute home paths, emails or IPs. A test in the new test file reads it and asserts the headings and the absence of the em dash, the same shape as the existing walkthrough test.
6. **Gates:** `uv run pytest -q` (Colima up, `scripts/db-up` run) and `uv run ruff check && uv run ruff format --check && uv run mypy`. Also run `scripts/scan-identity`, ignoring the known `stories/st-445e-*.md` hit.

## Risks
- Dagster's `build_run_status_sensor_context` and `for_run_failure()` signatures vary by version. The implementer must inspect the installed 1.13.31 API instead of guessing.
- Run tags in the success test must reach the run. The implementer should use `execute_in_process(tags=...)` or `materialize(tags=...)`.

## Implementation Notes

- 2026-11-21T12:40:22.258Z: Planner returned both tasks in one batch; orchestrator ran them as two serial batches since the checks build on the alerts code. Named touches extension: src/fire_exposure/freshness.py holds the freshness query because orchestration/ may hold no SQL. Build-flow done: both batches reviewed clean; final verification 712 passed, ruff and mypy clean; dagster definitions validate exits 0 without the Discord and Kuma env vars. Identity scan shows only the known st-445e note hit.

## Questions
