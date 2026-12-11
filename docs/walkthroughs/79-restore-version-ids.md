# 79 Restore version ids

## What changed

- `fire-exposure ref load-osm` has two new options, `--version-id N` and `--extract-date YYYY-MM-DD`. With `--version-id` on a landed filtered PBF that `ref fetch-osm` never registered, it registers the row in `ref.building_version` under id N (this needs `--extract-date`), moves the identity sequence to the highest id, and loads the partition `ref.building_vN`. If the file is registered under another id, or id N belongs to another file, it exits 1 and writes nothing. Without the new options the command is unchanged and loads only a file that `ref fetch-osm` registered.
- `src/fire_exposure/cli/ref_load_osm.py` and `src/fire_exposure/load/buildings.py`: the options and the registration. The registered row holds `source_sha256` of 64 zeros (`UNKNOWN_SOURCE_SHA256`).
- `tests/test_restore_live.py`: test case B4, a restore of a dump whose mart refers to version id 2, after `ref load-osm --version-id 2`, plus the negative case with the wrong id. `tests/test_load_buildings.py` and `tests/test_cli_ref_load_osm.py` cover the loader and the command.
- `docs/runbooks/restore-local.md`: Part B step 5 reads the ids and landed files out of the dump, loads each version with its id, and checks `ref.building_version` by hand before the restore. The record bullets and the Still unknown paragraph say what B4 covers.
- `docs/architecture.md` and `docs/walkthroughs/15-buildings-load.md`: the command line shows the options. `docs/walkthroughs/75-restore-live.md` points here.
- The nightly dump and the off-site copy are unchanged, and ADR 0009 is untouched.
- The number is 79 because 78 is on main (`78-agents-purpose.md`).

## Why

Part B recreates `ref` before the restore, and `ref.building_version.version_id` is `GENERATED ALWAYS AS IDENTITY`. Reloading a file got the next free id, and on an empty `ref` that is 1. The mart rows of a restored dump name ids 1 and 2, so a wrong id lost the three foreign keys and nothing but the foreign keys showed it. The old step 5 also told the operator to run plain `ref load-osm --pbf <old file>` on an empty `ref`, which refused because nothing was registered.

Two alternatives were rejected.

- Dump `ref.building_version` and `ref.abs_edition` with the nightly dump. That changes what the dump holds, and so what the off-site copy of the newest dump holds, which ADR 0009 fixes. A restored `row_count` would also make `ref load-osm` report the version as unchanged without loading any buildings.
- A manual id check alone. It finds a wrong id but nothing could register the row under the right one.

The cost of the chosen route is the digest. The original download digest is not in the dump, so the registered row keeps 64 zeros in `source_sha256`. That value marks a version restored this way. `filtered_sha256` is computed from the landed file.

## How to check

```
uv run pytest -q tests/test_restore_live.py tests/test_load_buildings.py tests/test_cli_ref_load_osm.py tests/test_runbooks.py tests/test_architecture_doc.py
scripts/scan-identity
```

Expected: all tests pass (the db-marked ones need Colima and `scripts/db-up`), and the scan prints nothing. The commands that read the ids and landed files out of a dump were run against a dump made in the test container with `pg_dump -Fc -n meta -n core -n mart`.

## Likely questions

- **Why zeros in `source_sha256`?** The column is `NOT NULL` with a 64 hex digit check, and the download digest of the original extract is not in the dump or in `ref` after a restore. Zeros pass the check and cannot match a real digest, so a later reader can tell the row was restored.
- **What if a version was loaded twice?** A second `ref load-osm --version-id N` on a file that is registered under N and already loaded reports `unchanged building version N` and writes nothing. If the first run failed after registering, the row has a NULL `row_count` and a rerun with the same arguments loads it. A file registered under another id, or an id used by another file, exits 1 and writes nothing.
- **Does `ref fetch-osm` still work afterwards?** Yes. The identity sequence is moved to max(version_id), so the next fetch gets max plus 1 and cannot collide with a restored id.
- **What is not covered?** Nothing ran on luminosity. Two versions in one reload are not run anywhere, and B4 covers one version (id 2). The extract date is not read from the file for you: the runbook has you take it from the `as_of` date in `meta.fetch_log` or in the raw directory name, which is the original `extract_date` (the header replication timestamp, not the fetch time), and cross-check it with `osmium fileinfo` and the ops-log.
