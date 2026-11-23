# 29 Golden run

## What changed

- `scripts/make_golden_fixture.py` (new): extracts the fixture from luminosity, read-only. Every query is a `SELECT` inside `COPY ... TO STDOUT` with an `ORDER BY` on a unique key. `--out DIR` picks the output directory and `--check` regenerates into a temp directory and compares sha256 of every file with `--out`. It refuses an `--out` that holds files but no `manifest.json`, and never deletes `NOTICE.md` or files it does not own.
- `tests/fixtures/golden_wooroloo/` (new, 348 KB): `firms/<SOURCE>_<date>.csv` (seven FIRMS-shaped files, one per sensor and day that has a hotspot in the clip), `ref_building.csv.gz` (781 rows), `ref_mesh_block.csv.gz` (211), `ref_postal_area.csv.gz` (7), `ref_static_heat_source.csv.gz` (header only, 0 rows), `manifest.json` (bbox, dates, row counts, building version hashes, ABS edition) and `NOTICE.md` (ODbL for OSM buildings, CC BY 4.0 for ABS, NASA FIRMS acknowledgement, the clip, regeneration).
- `src/fire_exposure/demo.py` (new): loads the fixture into a migrated database and runs the pipeline for each day from 2021-01-31 to 2021-02-06. Reference tables go in through staged COPY. Hotspot files are landed with `landing.store_raw` and `landing.record_fetch` into a temporary landing root, then loaded with the project's own hotspot step. Then `compute_exposure` runs per day. It also holds `snapshot` (a clock-free view of the mart, history and slices) and `exposed_rows`.
- `src/fire_exposure/cli/hotspots.py`: new public `load_landed`, a thin wrapper over the existing `_load` so the demo does not call a private name. No behaviour change.
- `src/fire_exposure/cli/demo.py` (new): `fire-exposure demo [--dsn] [--database] [--fixture]`. It drops and recreates one database (default `demo`), migrates it, runs the fixture and prints the exposed rows. It makes no network call and never reads the FIRMS key.
- `tests/test_golden_run.py` and `tests/test_golden_run/test_golden_mart_matches_stored_output.yml` (new): the stored-output regression, a byte-identical rerun check, the mutation test, the POA 6558 figure and the offline `demo` test, plus argument error cases.
- `tests/test_make_golden_fixture.py` (new): unit tests for the extraction script with a faked `docker` call (ORDER BY on every select, read-only SQL, deterministic gzip, install and `--check` behaviour, error mapping).
- `pyproject.toml` and `uv.lock`: `pytest-regressions` in the dev group; `[tool.mypy] files` is now `["src", "scripts"]` so the script is type checked.
- No migration.

Deviation from the spec text. The spec writes the transport as `docker -H ssh://luminosity exec -T ...`. `-T` is a `docker compose exec` flag, and plain `docker exec` fails with `unknown shorthand flag: T`. The script uses `docker -H ssh://luminosity exec -i -e PGOPTIONS=-cdefault_transaction_read_only=on fire-exposure-postgis-1 psql ...`, so the session is read-only. The other form in the spec (`ssh luminosity 'docker exec -i ...'`) was not needed, because the `-H` form worked first time.

## Why

- The clip is the requested box, west 116.20, east 116.45, south -31.90, north -31.70, unshrunk, from 2021-01-31 to 2021-02-06. It holds 781 buildings, 211 Mesh Blocks, 7 Postal Areas and 0 static heat cells. `du -sk tests/fixtures/golden_wooroloo` prints `348`, under the 2048 limit.
- Hotspots are stored as FIRMS-shaped CSV and go through `cli.hotspots.load_landed` from a temp landing root, not as `core.hotspot` inserts. The golden run then covers landing, the fetch log, the parser, sensor-day slice replacement, exposure and history. If any of those change, the regression moves. No step calls the network, and the demo test patches `socket.socket.connect` and the opener to prove it.
- Geometries are gzipped WKB hex, and every COPY is ordered. gzip is written with an empty filename and mtime 0. That makes the files byte-identical between runs. `built_at` is left out of the heat-mask extract so no timestamp enters the output.
- The default profile has `apply_static_mask` true, so the golden run uses the post-mask path. The fixture carries the `ref.static_heat_source` rows that intersect the clip. There are none, so the table is empty and the mask join still runs, with nothing to remove.
- The regression compares `demo.snapshot`, which leaves out timestamps and run ids (`computed_at`, `meta.run` ids, fetch times). Those change on every run and would make the file churn. The YAML keeps the history `version_no` and `row_count` values and every figure. `content_sha256` is not stored there. It is compared run to run in `test_two_runs_are_byte_identical`.
- The dev dependency `pytest-regressions` gives `data_regression`, which stores the snapshot as YAML and prints a diff when it changes. The pattern is adapted from the swan-wetland-change golden test (provenance comment in the test file).

## How to check

Colima running and `scripts/db-up` run first. Gates, run on 2026-11-23:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
du -sk tests/fixtures/golden_wooroloo
```

Results on 2026-11-23:

- `uv run pytest -q`: `1101 passed, 1 skipped, 3 deselected, 1 warning in 929.34s`, exit 0.
- `uv run ruff check`: `All checks passed!`. `uv run ruff format --check`: `228 files already formatted`. `uv run mypy`: `Success: no issues found in 52 source files`.
- `scripts/scan-identity` prints only the 6 lines it printed before this story, all in `stories/` files (st-445e line 54, st-6527 lines 17 and 33, st-a4a6 line 187). This story adds none.
- `du -sk tests/fixtures/golden_wooroloo` prints `348`.

Regenerate twice and compare. Ran at 06:32Z on 2026-11-23 (outside the 02:10Z to 04:00Z nightly window), reading luminosity read-only through `docker -H ssh://luminosity`, from lux. It took 54 s:

```
uv run python scripts/make_golden_fixture.py --out /tmp/golden_second
```

Then the committed tree and the second tree, side by side (`shasum -a 256` on macOS, `sha256sum` on Linux), with `NOTICE.md` left out because the script does not own it:

```
(cd tests/fixtures/golden_wooroloo && find . -type f ! -name NOTICE.md | sort | xargs shasum -a 256) > a.txt
(cd /tmp/golden_second && find . -type f | sort | xargs shasum -a 256) > b.txt
diff a.txt b.txt && echo IDENTICAL
```

The diff printed nothing and `IDENTICAL` followed. The 12 hashes are:

```
391cd6ca...15e30c59  firms/MODIS_SP_2021-02-01.csv
d8ba9870...76e73143  firms/VIIRS_NOAA20_SP_2021-02-01.csv
99194fdd...e2793b16  firms/VIIRS_NOAA20_SP_2021-02-02.csv
9755e137...e9938a67  firms/VIIRS_NOAA20_SP_2021-02-03.csv
7ab4b7e9...a8b232f4  firms/VIIRS_SNPP_SP_2021-02-01.csv
7afb790c...e7e47ee6  firms/VIIRS_SNPP_SP_2021-02-02.csv
a1b1a524...cf65102a  firms/VIIRS_SNPP_SP_2021-02-03.csv
6125f356...47251d46  manifest.json
5b3e7345...a8ee0722  ref_building.csv.gz
523893ec...23198d0b  ref_mesh_block.csv.gz
e58df047...409710b2  ref_postal_area.csv.gz
8bf1aade...05dd8ca0  ref_static_heat_source.csv.gz
```

(The first and last eight hex digits of each; the script prints the full values.) `uv run python scripts/make_golden_fixture.py --check` also ran and printed `make_golden_fixture: fixture matches the live data`, exit 0. On the database side, `test_two_runs_are_byte_identical` builds two databases and compares the snapshot and every `content_sha256` in the history.

The golden test and the mutation test:

```
uv run pytest -q tests/test_golden_run.py
```

The mutation test copies the fixture to a temp directory, moves the SNPP hotspot nearest (116.328, -31.783) on 2021-02-01 half a degree east, builds a second database, asserts the 6558 1000 m hotspot count drops, and asserts that `data_regression.check` fails against a scratch copy of the stored YAML. To see the failure itself I ran the same steps without the expected-failure wrapper in a throwaway test file (since deleted). The pytest-regressions output began:

```
E           AssertionError: FILES DIFFER:
E           --- 
E           +++ 
E           (hunk header omitted)
E              poa_code_2021: '6082'
E              radius_m: 1000
E              utc_date: '2021-02-01'
E           -- abs_dwellings_exposed: 25.088061
E           +- abs_dwellings_exposed: 25.086865
E              building_version_id: 1
E              buildings_exposed: 4
E              filter_profile: default
E              hotspots: 149
E           -  osm_buildings_per_dwelling: 0.159438
E           +  osm_buildings_per_dwelling: 0.159446
```

The broken fixture exists only in a temp directory and is never committed. The mutation test also points `fullpath` at a scratch copy, so `--force-regen` cannot overwrite the committed YAML with a mutated snapshot.

The reference point for the mutation is (116.328, -31.783), not the townsite (116.31, -31.80). No SNPP detection near the townsite is within 1 km of a 6558 building, so moving one there left the 1 km count at 7. The nearest detection to the chosen point is within 1 km.

The demo, run at 06:33Z against the local test database (`scripts/db-up`), trimmed to the POA 6558 lines:

```
uv run fire-exposure demo
date        postal area  radius  buildings exposed  hotspots
2021-02-01  6558     1000 m   19 buildings    7 hotspots
2021-02-01  6558     5000 m   70 buildings  307 hotspots
2021-02-01  6558    10000 m   71 buildings  687 hotspots
2021-02-02  6558     5000 m   30 buildings    3 hotspots
2021-02-02  6558    10000 m   71 buildings   22 hotspots
2021-02-03  6558     5000 m   30 buildings    6 hotspots
2021-02-03  6558    10000 m   71 buildings   13 hotspots
database demo on <loopback address>:55432
```

The last line shows the real loopback address from `scripts/db-up`, omitted here. The exit code was 0. The offline test is `uv run pytest -q tests/test_golden_run.py -k demo_makes_no_network`.

Comparison with luminosity for POA 6558, 2021-02-01, 1 km: the live run has 19 buildings and 7 hotspots, before and after the mask, and the golden run has 19 and 7. At 5 km the golden figures are 70 buildings and 307 hotspots, and at 10 km they are 71 and 687. Luminosity has 698 hotspots at 10 km. The difference of 11 is the set of hotspots at longitude 116.194 to 116.200 that lie just west of the clip. They are in range of 6558 buildings at 10 km but outside the box, so the fixture does not carry them. The building counts match because no building is lost: buildings are kept whole when they intersect the box.

## Likely questions

- Why a fixture and not a mini PBF? A PBF would put the OSM filter, the Mesh Block assignment and the ABS loaders inside the test, and each of those is already covered by its own tests. The golden run is about the mart and its history, so it starts from the loaded reference tables.
- Why not insert `core.hotspot` rows directly? That would skip landing, the fetch log, the parser and slice replacement, which are the steps most likely to drift. Files in the FIRMS shape go through the same code the daily run uses.
- What happens when the OSM extract or the ABS edition changes? Run the script on lux, read the diff of the fixture and the stored YAML, and re-run the golden test with `--force-regen` once the changes are explained. The manifest records the building version hashes and the ABS edition, so a changed source shows up there first.
- Why is `abs_dwellings_exposed` rounded in the regression? It is a floating sum of dwelling shares, and the last digits can differ across PostGIS and GEOS builds. It is rounded to six places so the file records the figure and not floating noise.
- Why does `demo` need a checkout? The fixture lives under `tests/fixtures/`, which is not part of the installed package. The command takes `--fixture` for a different location.
- Why is the mask empty here, and how is a non-empty mask covered? No heat cell intersects the Wooroloo box, which is the expected result for a bushland fire. The mask build and its effect on exposure are covered in `tests/test_heat_mask.py` and the exposure tests from story 28.
- What if the gzip output differs across machines? Compare the decompressed content (`gzip -dc`), which must match. Byte identity of the `.gz` files is guaranteed on one machine and one zlib build, and a different zlib may compress the same content differently.
