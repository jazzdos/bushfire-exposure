---
id: st-6881
title: Enforce append-only on meta.fetch_log and meta.verify with triggers
type: chore
priority: P3
depends_on: []
discovered_from: st-204e
touches: [docs/architecture.md, docs/walkthroughs/72-meta-append-only.md, src/fire_exposure/sql/migrations/7201_meta_append_only.sql, tests/test_meta_append_only.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-10
---

## Description

Found while writing docs/architecture.md (st-204e). The migration comments in src/fire_exposure/sql/migrations/0801_landing.sql (meta.fetch_log) and 3001_verify.sql (meta.verify) say both tables are append only, but nothing enforces it: only mart.exposure_history and its version table have the BEFORE UPDATE OR DELETE triggers that 1801_exposure_history.sql adds (it raises 'mart.% is append only'). A grep of src/ finds no UPDATE or DELETE on either meta table (only meta.run is updated, by runlog.py), so enforcing the stated rule changes no current code path. Applied migrations are never edited, so the triggers go in a new migration numbered per AGENTS.md. Out of scope for st-204e, which may not change behaviour. Shipping the migration to luminosity is not part of this story; it goes out with the next ordinary ship.

## Acceptance Criteria

- [ ] A new migration under src/fire_exposure/sql/migrations/ adds BEFORE UPDATE OR DELETE triggers on meta.fetch_log and meta.verify that raise an exception naming the table
- [ ] following the 1801_exposure_history.sql pattern; no existing migration file changes.
- [ ] A db-marked test shows INSERT into each table still works and UPDATE and DELETE on each raise.
- [ ] docs/architecture.md (Database section) states that both tables are append only by trigger
- [ ] and tests/test_architecture_doc.py still passes with the new migration stem named in the doc.
- [ ] docs/walkthroughs/NN-<slug>.md has the four walkthrough H2 headings; no new or changed file contains an em dash; scripts/scan-identity and scripts/scan-identity --history print nothing; uv run pytest -q and the lint gate pass.

## Implementation Plan

# Plan for st-6881: enforce append-only on meta.fetch_log and meta.verify

Verified in .worktrees/st-6881 (branch story/st-6881, clean). The story is implementable as written.

Facts found:
- Latest migrations are `3001_verify.sql` and `3801_hotspot_brightness.sql`; `1801_exposure_history.sql` holds the pattern (function `mart.exposure_history_refuse()` raising `'mart.% is append only'` with `TG_TABLE_NAME`, row-level `BEFORE UPDATE OR DELETE` triggers and statement-level `BEFORE TRUNCATE` triggers).
- AGENTS.md numbers migrations by story ref: story NN uses `NN01_<slug>.sql`. Walkthrough numbers 66-71 and 65 are taken or claimed by other stories (68 st-d91e, 69 st-d96e, 71 st-32a0, 70 exists). The next free ref is 72, so this story uses `docs/walkthroughs/72-meta-append-only.md` and migration `7201_meta_append_only.sql`. The runner orders by the 4-digit version, so 7201 sorts after 3801.
- No code in src/, tests/, deploy/, scripts/ or runbooks does UPDATE, DELETE or TRUNCATE on `meta.fetch_log` or `meta.verify` (grep checked). INSERTs: `landing.py` (fetch_log), `verify.py` (verify), tests insert directly (`tests/test_osm_fetch.py::_log_fetch`, `tests/test_dea_verify.py`). Each db test gets a fresh database, so triggers do not affect other tests.
- `docs/architecture.md` line 168 currently says the two meta tables "rely on code discipline and have no trigger"; the migrations table (lines 170-185) lists every migration stem and `tests/test_architecture_doc.py` requires each stem to be named in the Database section, and its reverse check requires every backticked stem in the doc to exist.
- Walkthrough structure: H2 sections What changed, Why, How to check, Likely questions (in that order); no em dash anywhere.

Steps (TDD):
1. Write `tests/test_meta_append_only.py` first (db-marked). Use fixtures `db_dsn` plus `connect` and `migrate` from `fire_exposure.db` (see `tests/test_exposure_history.py` `conn` fixture). Test cases: (a) INSERT into `meta.fetch_log` works; UPDATE, DELETE and TRUNCATE each raise `psycopg.errors.RaiseException` with message containing `meta.fetch_log is append only`, and the row is still there afterwards. (b) The same for `meta.verify` (insert a `meta.run` row first, as `tests/test_dea_verify.py` does, then a valid verify row with window_end = window_start + 7 and outcome 'missed' with all counts NULL). (c) Each trigger fires for the connecting superuser (implicit, as the tests connect as the admin). Run it and see it fail (no triggers yet).
2. Add `src/fire_exposure/sql/migrations/7201_meta_append_only.sql`: header comment explaining the two tables were declared append only in 0801_landing.sql and 3001_verify.sql, that enforcement is by triggers not REVOKE (superuser connects), that nothing in the code updates or deletes either table; `CREATE FUNCTION meta.append_only_refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'meta.% is append only', TG_TABLE_NAME; END; $$;` then `CREATE TRIGGER fetch_log_no_change BEFORE UPDATE OR DELETE ON meta.fetch_log FOR EACH ROW EXECUTE FUNCTION meta.append_only_refuse();`, `fetch_log_no_truncate BEFORE TRUNCATE ... FOR EACH STATEMENT`, and the same two for `meta.verify` (`verify_no_change`, `verify_no_truncate`). No existing migration file is edited. Re-run the new test; it passes.
3. Update `docs/architecture.md` Database section: replace the sentence on line 168 so it says append-only triggers exist on `mart.exposure_history`, `mart.exposure_history_version`, `meta.fetch_log` and `meta.verify`; the mart pair is refused by `mart.exposure_history_refuse()` and the meta pair by `meta.append_only_refuse()`; all refuse UPDATE, DELETE and TRUNCATE and fire for a superuser; the meta triggers came with `7201_meta_append_only`. Remove the "rely on code discipline" claim. Add the table row `| \`7201_meta_append_only\` | Append-only triggers on \`meta.fetch_log\` and \`meta.verify\`. |` after the `3801_hotspot_brightness` row. Optionally mention "append only by trigger" in the `meta` schema table row. Keep the doc em dash free.
4. Write `docs/walkthroughs/72-meta-append-only.md` with H1 `# 72 Meta append only` and exactly four H2 sections in order: What changed, Why, How to check, Likely questions. Content: files touched, trigger names and message, the TRUNCATE addition beyond the story's UPDATE and DELETE (same as 1801), the migration numbering reasoning (ref 72, 7201), that shipping to luminosity is not part of the story and goes with the next ordinary ship, how to check (the pytest command for the new file, a psql probe on the test db), likely questions (why triggers not REVOKE; will any code path break (no); what if a row must ever be corrected (a new migration that drops the trigger, deliberately)).
5. Gates: `uv run pytest -q tests/test_meta_append_only.py tests/test_architecture_doc.py`; then `uv run pytest -q` (needs Colima and `scripts/db-up`); `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `grep -rn $'\xe2\x80\x94'` over the new and changed files finds nothing.

What each test proves:
- `tests/test_meta_append_only.py` proves INSERT still works on both tables and UPDATE, DELETE and TRUNCATE are refused with a message naming the table, for a superuser connection, leaving the data intact.
- `tests/test_architecture_doc.py` (existing, unchanged) proves the new migration stem is named in the Database section and every backticked stem in the doc exists.
- Full suite proves no existing path (landing, verify, OSM fetch tests) is broken by the triggers.

## Implementation Notes

## Questions
