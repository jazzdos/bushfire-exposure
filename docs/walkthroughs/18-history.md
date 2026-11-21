# 18 History

## What changed

- `src/fire_exposure/sql/migrations/1801_exposure_history.sql` (new) adds the append-only history.
  - `mart.exposure_history_version` holds one row per version of a mart key (`utc_date`, `filter_profile`, `building_version_id`): `version_no` (from 1), `run_id`, `computed_at`, `content_sha256` and `row_count`. A version with zero rows is a valid row.
  - `mart.exposure_history` holds the mart rows of each version, with the same columns as `mart.exposure_daily` plus `run_id`, `computed_at`, `version_no` and `content_sha256`. It has a composite foreign key to the version table. There is no foreign key to `mart.exposure_computed`.
  - The function `mart.exposure_history_refuse()` raises `mart.<table> is append only`. Two triggers on each table call it: a row-level `BEFORE UPDATE OR DELETE` and a statement-level `BEFORE TRUNCATE`.
  - The view `mart.exposure_first_reported` returns the history rows at the lowest `version_no` per key. The view `mart.exposure_latest` returns the rows at the highest. Both read the version number from `mart.exposure_history_version`, not from the rows.
  - The header comment states the hash rule and the reasons for triggers and for the version table.
- `src/fire_exposure/exposure.py` (changed).
  - `append_history(conn, run_id, utc_date, profile, version)` hashes the key's `mart.exposure_daily` rows in SQL, reads the latest version for the key, and returns `None` when the hash is equal. Otherwise it inserts the next version header and the rows, and returns the new `version_no`.
  - `compute_exposure` calls it inside its transaction, after `runlog.merge_counts`.
  - `ExposureResult` gains `history_version_no: int | None = None`, and the log line includes it.
  - The module docstring gains rule 6.
- `tests/test_exposure_history.py` (new, 11 tests). Ten are database tests and one checks this note.
  - `test_two_identical_runs_leave_one_version`: two computes leave 8 rows at version 1 and one header.
  - `test_nrt_to_sp_replacement_adds_second_version`: an NRT-to-SP change adds version 2 with a different hash, and the version 1 rows equal their snapshot.
  - `test_update_delete_truncate_raise_as_superuser`: the connection is a superuser, and UPDATE, DELETE and TRUNCATE on both tables raise and leave the row counts unchanged.
  - `test_second_building_version_adds_its_own_history`: a second building version gets its own version 1 and leaves the first untouched.
  - `test_first_reported_and_latest_views`: the views return versions 1 and 2 after a change, and the same rows when there is one version.
  - `test_hash_matches_independent_computation`: the stored hash equals a hash built in Python from the mart rows.
  - `test_history_carries_run_id_and_computed_at`: rows carry the run id and a timestamp, and the mart checksum is unchanged by a rerun.
  - `test_empty_result_records_a_version_with_no_rows`: an empty compute writes one header with the hash of the empty string and no rows, and a rerun adds nothing.
  - `test_recompute_to_empty_hides_stale_rows_in_latest`: after every hotspot is removed, version 2 has zero rows, `mart.exposure_latest` returns nothing, and `mart.exposure_first_reported` still returns the 8 original rows.
  - `test_failure_rolls_back_history`: a missing run raises `LookupError` and leaves both tables empty.
  - `test_walkthrough_has_required_headings_in_order`: this note has the four headings in order and no em dash.

## Why

- Triggers, not REVOKE. The tests and the deployed stack connect as a superuser, and REVOKE does not restrict a superuser. A trigger fires for every role, so the table refuses changes whoever connects.
- The hash is computed in SQL over rows ordered by Postal Area and radius. The database produces the text form of each row, so the hash does not depend on a client library formatting floats. It is also independent of insert order.
- The append runs in the same transaction as the mart replace, so the mart and its history never disagree. It runs after `runlog.merge_counts`, so a missing run raises `LookupError` before any foreign key to `meta.run` can fail.
- A version is appended only when the hash changes. Reruns on unchanged inputs add nothing, and a real change adds the next version. This covers design section 5, re-run rule 4: an SP slice that replaces an NRT slice changes the result, and both the first report and the final answer are kept.
- No foreign key to `mart.exposure_computed`. That table is a derived marker that a mart reset can clear. History is a record and must survive such a reset.
- The version table. The rejected alternative stored rows only. When SP data removes every exposure for a date, the recompute has no rows to append, so nothing marks the change, and `mart.exposure_latest` keeps showing the older rows as the final answer. A header row per version, including one with zero rows, lets the views pick the highest version and return nothing. This is the same reason S16 added `mart.exposure_computed` for `mart.exposure_current`.
- The views take the minimum and maximum from the version table, so a latest version with zero rows gives no rows for that key.

## How to check

Colima must be running. `scripts/db-up` is safe to repeat.

```
scripts/db-up
```

Expected: no output, exit 0.

```
uv run pytest -q tests/test_exposure_history.py
```

Expected output:

```
...........                                                              [100%]
11 passed
```

The existing exposure tests are unchanged and still pass.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: the full suite passes and the lint, format and type checks report no problems.

```
scripts/scan-identity
```

Expected: no output, exit 0.

## Likely questions

- Why not REVOKE? REVOKE does not apply to a superuser, and the tests and the deployed stack connect as one. The triggers fire for every role, including a superuser. A superuser can still drop a trigger, so this guards against mistakes, not against a person with full control.
- Why a hash and not timestamps? Timestamps change on every run, so they cannot tell a rerun on the same inputs from a real change. The hash covers only the content, so a rerun adds nothing and a change adds a version. Mart rows stay timestamp-free, so the byte-identical rerun rule still holds.
- What happens on an empty recompute? It still writes a version header with `row_count` 0 and the hash of the empty string, and no history rows. If the previous version had rows, the hashes differ, so the empty result becomes the latest version and `mart.exposure_latest` returns nothing for the key. If the previous version was also empty, nothing is added.
- How do I get what was reported on the day versus the final answer? Read `mart.exposure_first_reported` for the first version and `mart.exposure_latest` for the highest. They are the same rows for a key that never changed. To see every version, read `mart.exposure_history` and `mart.exposure_history_version` directly.
- How is a second building version handled? The key includes `building_version_id`, so each version has its own `version_no` sequence starting at 1. Computing one version never changes the history of another.
- What about a different filter profile? The key includes `filter_profile`, so profiles are versioned separately in the same way.
- Why does the version table have its own triggers? A deleted header would let `mart.exposure_latest` fall back to an older version and show stale rows, so it needs the same protection as the rows.
