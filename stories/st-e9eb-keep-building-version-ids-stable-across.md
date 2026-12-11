---
id: st-e9eb
title: Keep building version ids stable across a live restore
type: task
priority: P2
depends_on: []
discovered_from: st-fbdf
touches: [docs/architecture.md, docs/runbooks/restore-local.md, docs/walkthroughs/15-buildings-load.md, docs/walkthroughs/75-restore-live.md, docs/walkthroughs/79-restore-version-ids.md, src/fire_exposure/cli/ref_load_osm.py, src/fire_exposure/load/buildings.py, tests/test_cli_ref_load_osm.py, tests/test_load_buildings.py, tests/test_restore_live.py]
exclusive: false
created: 2026-12-10
updated: 2026-12-11
---

## Description

ref.building_version.version_id is a serial. mart.exposure_computed mart.exposure_history and mart.exposure_history_version refer to it by foreign key. The nightly dump leaves out the ref schema so the live restore route in docs/runbooks/restore-local.md Part B reloads ref before pg_restore and depends on the reload giving the same version ids. tests/test_restore_live.py (st-fbdf) case B3 shows that a reload that assigns id 2 where the source had id 1 loses the three foreign keys. Options: dump ref.building_version and ref.abs_edition (small tables) with the nightly dump; or have ref load-osm accept an explicit version id; or document a manual id check before pg_restore. Choosing among them may need Jarrod if it changes what the nightly dump holds (ADR 0009 covers the off-site copy of the newest dump).

## Acceptance Criteria

- [ ] A live restore that follows the runbook keeps all three mart foreign keys to ref.building_version
- [ ] A db-marked test covers a source database whose building version id is not 1
- [ ] docs/runbooks/restore-local.md Part B states how the version ids are kept

## Implementation Plan

# st-e9eb plan: keep building version ids stable across a live restore

## Findings from the worktree (verified against code on main b968c5f)

- `ref.building_version.version_id` is `GENERATED ALWAYS AS IDENTITY` (migration `src/fire_exposure/sql/migrations/1401_building_version.sql`), not a plain serial. Columns: `extract_date`, `source_sha256` (NOT NULL, `^[0-9a-f]{64}$`), `filtered_sha256` (same check), `row_count`, `fetched_at`; UNIQUE `(source_sha256, filtered_sha256)`.
- `ref load-osm` (`src/fire_exposure/cli/ref_load_osm.py`, `src/fire_exposure/load/buildings.py`) does NOT register a version. `load_buildings` looks up `ref.building_version` by the PBF's sha256 and raises `BuildingLoadError` ("not registered ... run `ref fetch-osm` first") when absent. Registration happens only in `ref fetch-osm` (`sources/osm.py: insert_building_version`), which downloads a fresh, newer extract. So the current runbook Part B step 5 (`ref load-osm --pbf <old landed file>` on an empty `ref`) cannot work as written, and the story option "load-osm accepts an explicit version id" must also cover registering the row under that id.
- The original `source_sha256` (digest of the Geofabrik download) is not in the dump (`meta.fetch_log` holds only the filtered file's sha256, url and as_of), so a restored version row cannot recover it.
- Option choice: option 2 (explicit id on `ref load-osm`) plus a documented pre-restore id check. It does not change what the nightly dump or the off-site copy holds, so ADR 0009 is not touched and no owner question is needed. Option 1 (dump `ref.building_version` and `ref.abs_edition`) is rejected: it changes dump contents and off-site contents, and a restored `row_count` would make `load-osm` report `unchanged` without loading the partition.
- Walkthrough number: 78 is already taken on main (`78-agents-purpose.md`). Use 79 unless `ls docs/walkthroughs` and `git branch -a` / other worktrees show 79 is taken, then the next free number.

## Design

`fire-exposure ref load-osm [--pbf P] [--version-id N] [--extract-date YYYY-MM-DD] [--dsn D]`, and `load_buildings(dsn, *, pbf, ogr2ogr=None, version_id=None, extract_date=None)`.

- Neither new option given: behaviour exactly as today.
- `--extract-date` without `--version-id`: CLI usage error, exit 2, message on stderr.
- `--version-id N` and the file is registered (filtered sha matches a row; newest `version_id` as today): if that id is not N, raise `BuildingLoadError` naming both ids and write nothing; if it is N, continue as today.
- `--version-id N` and the file is NOT registered: needs `--extract-date` (else `BuildingLoadError`, nothing written). If a row with `version_id = N` exists, raise `BuildingLoadError` (nothing written). Otherwise, under the existing advisory lock, `INSERT INTO ref.building_version (version_id, extract_date, source_sha256, filtered_sha256) OVERRIDING SYSTEM VALUE VALUES (N, date, UNKNOWN_SOURCE_SHA256, <pbf sha256>)`, then `SELECT setval(pg_get_serial_sequence('ref.building_version','version_id'), (SELECT max(version_id) FROM ref.building_version))` so a later `fetch-osm` gets max+1 and cannot collide. `UNKNOWN_SOURCE_SHA256 = "0" * 64` (a module constant; documented as "download digest unknown, row restored from a landed file"). Then load as today. CLI prints one extra first line `registered building version N (source digest unknown)` only when it registered.
- A failed load after registration leaves the row with `row_count` NULL, as `fetch-osm` does today; a rerun with the same flags finds it registered with id N and loads.

## Steps

1. `src/fire_exposure/load/buildings.py` and `src/fire_exposure/cli/ref_load_osm.py`: implement the design above; update the module docstring rules (add a rule for explicit ids) and `BuildingLoadResult` (add `registered: bool = False`, keep existing fields and positional order). Tests: `tests/test_load_buildings.py` (db) and `tests/test_cli_ref_load_osm.py` (db plus one non-db usage test).
   - Loader tests prove: unregistered file with `version_id=3, extract_date` registers id 3, creates partition `ref.building_v3`, row_count set, `source_sha256` is 64 zeros; the identity sequence continues at 4 (`insert_building_version` of another extract returns 4); a rerun returns `unchanged` and registers nothing; registered-as-1 file with `version_id=2` raises and changes nothing; missing `extract_date` raises, no row and no partition; an id already used by a different file raises and changes nothing; default call (no new args) unchanged.
   - CLI tests prove: output lines for the explicit-id path; `--extract-date` alone exits 2; a bad date exits 2; the existing tests still pass.
2. `tests/test_restore_live.py` (db): add case B4 (a source whose building version id is not 1) and its fixture. Proves AC1 and AC2: after migrate, `ref load-abs`, `ref load-osm --pbf <fixture> --version-id 2 --extract-date <date>`, `pg_restore --clean --if-exists` exits 0 with empty stderr, no error blocks, the three mart foreign keys exist, non-ref inventory equals the source's, `meta`/`core`/`mart` row counts equal the source's, and `ref.building_version` holds exactly id 2. Update the module docstring with a B4 paragraph.
3. Docs: `docs/runbooks/restore-local.md` Part B states how ids are kept (step 5 rewritten around `--version-id` and `--extract-date`, with the pre-restore id check and the unknown source digest noted; stale "still unknown" text updated; the B3 bullet points at the fix), new `docs/walkthroughs/79-restore-version-ids.md` (H2s What changed / Why / How to check / Likely questions), list it wherever walkthroughs are indexed, update `docs/walkthroughs/75-restore-live.md` where it says the load-osm id behaviour is unknown, `docs/walkthroughs/15-buildings-load.md` and `docs/architecture.md` command table row mention the new options.
4. Gates: `uv run pytest -q`; `uv run ruff check && uv run ruff format --check && uv run mypy`; `scripts/scan-identity`. No em dashes, no home paths, IPs or emails in tracked files. Nothing runs on luminosity.

## What the tests prove, in short

- Loader and CLI tests: the explicit-id registration is correct, safe on conflicts and does not break the sequence.
- B4 in `tests/test_restore_live.py`: the documented route keeps all three FKs when the source id is 2, which B3 showed was lost under the old route.
- Existing runbook and architecture structure tests (`tests/test_runbooks.py`, `tests/test_architecture_doc.py`, `tests/test_readme_walkthrough.py`) keep the docs consistent with the CLI.

## Implementation Notes

- 2026-12-11T01:19:54.860Z: story done ran no command gates: type task has no entry in config.json defaults (feature, bug, chore only), and resolveGates falls back to an empty list, so the evidence file lists no gates. The merged tree 8ac7b42 is byte-identical to the story branch tree that build-flow's final verification ran on (main did not move between base b968c5f and the merge): pytest 1770 passed, 1 skipped, 3 deselected, matching collect-only 1771; ruff check, ruff format --check and mypy clean. Fix filed as a separate story.

## Questions
