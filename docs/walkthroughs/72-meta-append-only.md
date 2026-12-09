# 72 Meta append only

## What changed

- `src/fire_exposure/sql/migrations/7201_meta_append_only.sql`: the function `meta.append_only_refuse()` and four triggers. `fetch_log_no_change` and `verify_no_change` are row-level BEFORE UPDATE OR DELETE triggers on `meta.fetch_log` and `meta.verify`. `fetch_log_no_truncate` and `verify_no_truncate` are statement-level BEFORE TRUNCATE triggers on the same tables. Each raises `meta.<table> is append only`. The shape copies `mart.exposure_history_refuse()` in `1801_exposure_history.sql`.
- TRUNCATE is refused as well as UPDATE and DELETE. The story wording names only UPDATE and DELETE; TRUNCATE is included because it is the same way to lose rows and `1801_exposure_history.sql` refuses it too.
- `tests/test_meta_append_only.py`: for each of the two tables, a test that INSERT works, and tests that UPDATE, DELETE and TRUNCATE each raise `RaiseException` naming the table and leave the row present and unchanged. It needs the test database.
- `docs/architecture.md`: the Database paragraph on append-only triggers now lists all four tables and the two functions, and no longer says the meta pair rely on code discipline. The migration table has a `7201_meta_append_only` row.
- This file.
- The number is 7201 because the board ref is 72. Refs 68, 69, 70 and 71 are taken by other stories.
- No existing migration is edited. Nothing was shipped to luminosity; the migration goes out with the next ordinary ship.

## Why

`meta.fetch_log` is described as append only in `0801_landing.sql` and `meta.verify` in `3001_verify.sql`, but nothing enforced it. A stray UPDATE or DELETE would have rewritten the record of what was landed or verified without any error.

- **Triggers, not REVOKE.** The tests and the deployed stack connect as a superuser, which REVOKE does not restrict. Triggers fire for a superuser.
- **No code path is affected.** A search of `src/` finds no UPDATE or DELETE on either table.

## How to check

```
uv run pytest -q tests/test_meta_append_only.py tests/test_architecture_doc.py
```

Expected: every test passes. The first file needs Colima and `scripts/db-up`.

On a migrated test database, in psql:

```
INSERT INTO meta.fetch_log (dataset, as_of, url_redacted, path, sha256, bytes)
VALUES ('probe', '20261120T030405Z', 'u', 'p', repeat('a', 64), 1);
UPDATE meta.fetch_log SET path = 'q';
DELETE FROM meta.fetch_log;
TRUNCATE meta.fetch_log;
```

Expected: the INSERT succeeds and the other three fail with `meta.fetch_log is append only`. Run it on a throwaway database only, because the probe row stays.

## Likely questions

- **Why triggers and not REVOKE?** The stack connects as a superuser, so REVOKE would restrict nothing. This is the same reason `1801_exposure_history.sql` gives.
- **Will any code break?** No. A grep of `src/` finds no UPDATE or DELETE on either table.
- **How would a row ever be corrected?** By a deliberate later migration that drops the trigger, makes the change and recreates the trigger. That leaves a record in `meta.schema_migrations`.
- **Why is TRUNCATE refused when the story names only UPDATE and DELETE?** TRUNCATE removes every row and skips row-level triggers, so leaving it open would defeat the point. It matches the history tables.
