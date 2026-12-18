# 85 First run after the 2026-12-17 ship

## What changed

No code changed in this story. It reads the first daily run after the ship of 2026-12-17 and records what it found. What is added to the repo:

- `docs/ops-log.md`: the entry `## 2026-12-18 First daily run after the 2026-12-17 ship`, with the clock and preflight, the daily runs, the site publish run, the fetch log and triggers, the public site, the deviations and the acceptance criteria.
- `docs/walkthroughs/85-first-run-after-ship.md`: this file.
- `tests/test_first_run_after_ship_records.py`: pins the entry (once, and directly after the ship entry), its recorded values and its verdicts, and pins this file.

What the readings showed, by the luminosity clock on 2026-12-18:

- The clock read 04:33:53Z, inside 04:30Z to 15:00Z, with 0 Dagster runs in progress.
- The first `daily_refresh` tick, at about 02:17Z, created five `daily_assets` runs for the partitions 2026-12-13 to 2026-12-17. All five are SUCCESS. They logged 40 asset checks, of which 39 passed. The one that did not is the advisory `low_buildings_per_dwelling` check of the 2026-12-17 partition (WARN, 2 violating rows).
- The `site_after_daily` sensor then requested one `site_job` run, which is SUCCESS (02:22:31Z to 02:22:41Z).
- The daily runs added 15 rows to `meta.fetch_log` (3 datasets for each of 5 partitions), by insert only. The four append-only triggers of migration 7201 are present, and the run logs hold 0 ERROR events and 0 messages containing `append only`.
- `data/postal_areas.geojson` on the public site returns HTTP 200 with 385 features, one for each of the 385 `ref.postal_area` rows, with the same code sets and `poa_code_2021` as the only property.

All four acceptance criteria are Met.

## Why

- **No manual run.** The site is published only by the `site_after_daily` sensor after a daily run. A manual partition run or site run would hide whether the schedule and the sensor work after the ship, so none was made and the story waited for the real tick.
- **One-shot and read-only.** Each reading ran once and changed nothing: Dagster GraphQL queries, Postgres with `default_transaction_read_only` on, and one `curl`. No retry was used to get a better answer, and reviewers read the recorded readings and do not repeat them.
- **Closes st-3975 criterion 4.** The check of the published `data/postal_areas.geojson` was open because the site had not been published since the ship.
- **Checks the 7201 triggers under a real run.** Migration 7201 made `meta.fetch_log` and `meta.verify` append only. A daily run is the first real workload that inserts into `meta.fetch_log` after the migration, so a run that finishes SUCCESS with no `append only` error confirms the triggers allow the pipeline's inserts.

## How to check

```
uv run pytest -q tests/test_first_run_after_ship_records.py
```

Expected: every test passes, with no failures.

The db tests need the test server, so run `scripts/db-up` first for the full gates.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
scripts/scan-identity --history
scripts/identity-scan.sh --branch
```

Expected: the whole suite passes, ruff reports all checks passed and all files formatted, mypy reports no issues, and the three scans print nothing.

The live checks are read-only. Run them only inside 04:30Z to 15:00Z with no run in progress. The Postgres one is:

```
ssh luminosity 'docker exec -e PGOPTIONS=-cdefault_transaction_read_only=on $(docker ps -q --filter label=com.docker.compose.project=fire-exposure --filter label=com.docker.compose.service=postgis) psql -U postgres -d exposure -Atc "select tgname from pg_trigger where tgrelid in ('"'"'meta.fetch_log'"'"'::regclass, '"'"'meta.verify'"'"'::regclass) and not tgisinternal order by 1"'
```

Expected: the four triggers `fetch_log_no_change`, `fetch_log_no_truncate`, `verify_no_change` and `verify_no_truncate`. The Dagster runs are readable in the webserver at its tailnet address, or by a GraphQL query from inside the webserver container to `http://localhost:3000/graphql`.

## Likely questions

- **Why do the checks wait until 04:30Z?** Luminosity runs the daily pipeline and the backup on timers, and the rule for ops work is to act only inside 04:30Z to 15:00Z, clear of the 02:17Z `daily_refresh` tick and the 15:30Z backup, and with no run in progress. Nothing here may disturb a job.
- **Why is the CloudFront domain not written down?** It is account-specific, so it is kept out of tracked text other than the README link, and the records test refuses it in the entry and in this file. The ops-log entry says only the public CloudFront domain recorded in the README.
- **What would Not met mean?** A criterion marked Not met would show a real fault, such as a failed run, a failed blocking check, an `append only` error, a non-200 answer or a feature count that differs from `ref.postal_area`. The entry would carry the evidence and a follow-up story id, and nothing would be fixed or retried inside this story. This time no criterion is Not met.
- **Does the failed advisory check matter?** No. `low_buildings_per_dwelling` is advisory by design, the run is SUCCESS and no blocking check failed. It is noted as an observation.
- **Why does `meta.fetch_log.run_id` not match the Dagster run ids?** The column holds the id of the pipeline run in `meta.run`. The entry matches the 15 rows to the five daily partitions through that table.
