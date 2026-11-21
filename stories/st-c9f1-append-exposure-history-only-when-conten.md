---
id: st-c9f1
title: Append exposure history only when content changes
type: feature
epic: st-bbd0
priority: P1
depends_on: [st-f5e9]
touches: [docs/walkthroughs/18-history.md, src/fire_exposure/exposure.py, src/fire_exposure/sql/migrations/1801_exposure_history.sql, tests/test_exposure_history.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

Design section 5 (`mart.exposure_history`, re-run rule 4). An append-only table with the mart columns plus `run_id`, `computed_at`, `version_no` and `content_sha256` (sha256 over the rows of one (date, profile, building version), in key order). In the same transaction as the mart replace, a new history version for that (date, profile, building version) is inserted only when the hash differs from its latest history version. Views `mart.exposure_first_reported` and `mart.exposure_latest` give "what was reported on the day" and "the final answer", each per (date, profile, building version).
- Append-only is enforced by a `BEFORE UPDATE OR DELETE` row trigger and a `BEFORE TRUNCATE` statement trigger that raise, not by `REVOKE`, because tests and the deployed stack connect as a superuser, which `REVOKE` does not restrict.

## Acceptance Criteria

- [ ] Two identical runs for a date leave exactly one history version (db test).
- [ ] Replacing an NRT slice with SP and recomputing adds a second version and leaves the first unchanged (db test).
- [ ] `UPDATE`, `DELETE` and `TRUNCATE` on `mart.exposure_history` raise, run as the `postgres` superuser (db test).
- [ ] A run for the same date under a second building version adds a history version for that version and leaves the first version's history unchanged (db test).
- [ ] `mart.exposure_first_reported` returns the first version's rows and `mart.exposure_latest` the newest (db test).
- [ ] `docs/walkthroughs/18-history.md` exists with the four walkthrough headings.

## Implementation Plan

# st-c9f1 plan: append exposure history only when content changes

Verified in the worktree `.worktrees/st-c9f1`. Prerequisites S16 and S17 are merged: `mart.exposure_daily` has 9 columns (key: utc_date, filter_profile, building_version_id, poa_code_2021, radius_m; plus buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling). `compute_exposure` in `src/fire_exposure/exposure.py` replaces the rows for (date, profile, version) in one transaction under the date advisory lock, then calls `runlog.merge_counts`. Latest migration is `3801_hotspot_brightness.sql`; story 18 uses `1801_exposure_history.sql` (migrations apply in ascending version order, so it runs after 1701). No history code exists yet. Tests connect as `postgres` (superuser) via `db_dsn`. Pattern for DB tests: `tests/exposure_helpers.py` (`eh`) and `tests/test_exposure.py`.

Design decisions
- A version table `mart.exposure_history_version` (key, `version_no`, `run_id`, `computed_at`, `content_sha256`, `row_count`), PK (utc_date, filter_profile, building_version_id, version_no), one row per version including versions with zero rows. Without it an empty recompute cannot be stored and `mart.exposure_latest` would keep showing stale rows after SP removes every exposure (orchestrator amendment; the same reason S16 added `mart.exposure_computed`).
- The row table `mart.exposure_history`: the 9 mart columns, plus `run_id uuid NOT NULL REFERENCES meta.run (run_id)`, `computed_at timestamptz NOT NULL DEFAULT now()`, `version_no integer NOT NULL CHECK (version_no >= 1)`, `content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$')`. Primary key (utc_date, filter_profile, building_version_id, version_no, poa_code_2021, radius_m), FK on (key, version_no) to `mart.exposure_history_version`. `building_version_id` references `ref.building_version`. No FK to `mart.exposure_computed` (history must outlive mart resets).
- Hash = sha256 hex of `string_agg((poa_code_2021, radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling)::text, '|' ORDER BY poa_code_2021, radius_m)` over the mart rows for the key, computed in SQL. Float text output is stable, and the mart is already byte-identical on rerun.
- Append rule, inside the same transaction as the mart replace, after the mart insert and after `runlog.merge_counts` (so a bogus run still raises LookupError as `test_failure_rolls_back_mart_and_counts` expects): if no version exists for the key or the latest version's `content_sha256` differs (an empty row set hashes the empty string), insert a `mart.exposure_history_version` row with `version_no = max + 1` (1 when none), the run id, `now()`, the hash and the row count, then the mart rows (possibly none) into `mart.exposure_history`. The date advisory lock already serialises writers, so `version_no` needs no extra lock.
- An empty result is a version with zero rows: it gets a `mart.exposure_history_version` row and no `mart.exposure_history` rows, so `mart.exposure_latest` shows nothing for that key.
- Append-only is enforced by triggers, not REVOKE: plpgsql function `mart.exposure_history_refuse()` raising an exception, a `BEFORE UPDATE OR DELETE ... FOR EACH ROW` trigger and a `BEFORE TRUNCATE ... FOR EACH STATEMENT` trigger, on both history tables.
- Views, each exposing all history columns, per (utc_date, filter_profile, building_version_id): `mart.exposure_first_reported` takes the rows of the minimum version_no in `mart.exposure_history_version` for the key, `mart.exposure_latest` those of the maximum, so a latest version with zero rows gives no rows.

Steps (TDD, tests first)
1. Write `tests/test_exposure_history.py` (db-marked tests, fixtures copied from `test_exposure.py`: `conn` via `eh.migrated(db_dsn)`). Run them and watch them fail.
2. Create `src/fire_exposure/sql/migrations/1801_exposure_history.sql` (version table, row table, trigger function, two triggers on each table, two views, header comment explaining the rules and how an empty result is recorded).
3. Add `append_history(conn, run_id, utc_date, profile, version) -> int | None` to `src/fire_exposure/exposure.py` (returns the new version_no, or None when the hash is unchanged), call it inside the existing `with conn.transaction():` block after `runlog.merge_counts`, add `history_version_no: int | None = None` to `ExposureResult` (default last, so existing constructions keep working), extend the module docstring with rule 6, and log the version at info level. Reuse `date_lock_key`-protected transaction; do not open another transaction.
4. Write `docs/walkthroughs/18-history.md` with H2 sections in order: What changed, Why, How to check, Likely questions. No em dashes. Include how an empty recompute is recorded as a zero-row version and why rows-only storage was rejected, why triggers and not REVOKE (superuser bypasses REVOKE), why hash in SQL, and why the append happens after merge_counts.
5. Gates: `uv run pytest -q` (Colima running, `scripts/db-up` first) and `uv run ruff check && uv run ruff format --check && uv run mypy`, plus `scripts/scan-identity` printing nothing.

Tests in `tests/test_exposure_history.py` and what each proves
- `test_two_identical_runs_leave_one_version`: hand fixture (`eh.seed_hand_fixture`), compute twice; history has 8 rows for the key, all `version_no = 1`. Proves idempotent re-run (acceptance 1).
- `test_nrt_to_sp_replacement_adds_second_version`: compute with an NRT hotspot slice, snapshot the history rows, replace the slice with SP data that changes the result (use `fire_exposure.load.hotspots.replace_slice` if practical, otherwise delete the NRT hotspot, set the slice product to SP, and insert a hotspot at another position via SQL), recompute. Assert version 2 exists, the version 1 rows are byte-identical to the snapshot, and the two `content_sha256` values differ (acceptance 2).
- `test_update_delete_truncate_raise_as_superuser`: assert `SELECT rolsuper FROM pg_roles WHERE rolname = current_user` is true, then `UPDATE`, `DELETE` and `TRUNCATE mart.exposure_history` each raise `psycopg.errors.RaiseException` (or `psycopg.Error` with the trigger message), and the row count is unchanged afterwards (acceptance 3).
- `test_second_building_version_adds_its_own_history`: two loaded versions, compute the same date under each; history has version_no 1 for each version, and the first version's rows are unchanged after the second run (acceptance 4).
- `test_first_reported_and_latest_views`: after a changed recompute, `mart.exposure_first_reported` returns exactly the version 1 rows and `mart.exposure_latest` the version 2 rows for the key, and a key with one version appears identically in both (acceptance 5).
- `test_hash_matches_independent_computation`: recompute the sha256 in Python from the mart rows ordered by (poa, radius) in the same text form (or via a separate SQL expression) and compare to `content_sha256`; proves the hash covers the rows in key order.
- `test_history_carries_run_id_and_computed_at`: rows hold the run's id and a non-null computed_at; mart `exposure_daily` rows still have no timestamps (`mart_checksum` unchanged across reruns).
- `test_empty_result_records_a_version_with_no_rows`: a compute with nothing exposed writes one version row (row_count 0, hash of the empty string) and no history rows; a rerun adds nothing.
- `test_recompute_to_empty_hides_stale_rows_in_latest`: hand fixture computed (version 1, 8 rows), then every hotspot for the day deleted and recomputed: version 2 has row_count 0, `mart.exposure_latest` returns nothing for the key, `mart.exposure_first_reported` still returns the 8 rows.
- `test_failure_rolls_back_history`: a bogus run (as in `test_failure_rolls_back_mart_and_counts`) leaves no history row.
- `test_walkthrough_has_required_headings_in_order`: `docs/walkthroughs/18-history.md` has the four H2 headings exactly once, in order, and no em dash (acceptance 6; pattern from `tests/test_firms_client.py`).
- Existing `tests/test_exposure.py`, `test_exposure_schema.py` and `test_exposure_dwellings.py` must still pass unchanged.

## Implementation Notes

- 2026-11-21T08:34:51.072Z: Plan amended by the orchestrator: the planner stored rows only, so a recompute that finds nothing could not be recorded and mart.exposure_latest would keep stale rows after SP removes every exposure. Added an append-only mart.exposure_history_version table (one row per version, including zero-row versions); the views take min and max version_no from it.

## Questions
