# 69 Method

## What changed

- `docs/method.md`: an explanation, for a reader arriving after the repository goes public, of how the exposure figures are computed. It has nine H2 sections: Summary, Inputs, Distance bands and buffers, Mesh blocks to postcodes, Buildings and dwellings, Static heat-source mask, Reported and final figures, Lineage and Known limits. The facts come from the repo files and `docs/ops-log.md` only.
- `tests/test_method_doc.py`: a test that needs no database. It asserts the nine headings in order, that every `schema.name` table or view in the document is created by a migration in `src/fire_exposure/sql/migrations/`, that the radii, SRID, filter-profile values and heat-mask thresholds quoted in the document equal `src/fire_exposure/profiles.toml` and `src/fire_exposure/heat_mask.py`, that every link and cited repo path resolves, that Lineage names every published `data/` file listed in `src/fire_exposure/publish/site.py` and the tables behind them, and that the document and this walkthrough hold no em dash, IP, home path, 12-digit number or email. Mutation tests run each rule on a bad sample built in memory.
- This file.
- No change to `src/`, any migration, `README.md` (story D6, st-32a0, adds the README link), `docs/architecture.md` or `AGENTS.md`. No luminosity contact and no pipeline command was run.

### Where the records disagree with each other or the code

Each item gives the sources and the choice made in `docs/method.md`: the code wins. None of the older records is edited.

1. Radii. The story says the "default profile radii", but the radii are the top-level `radii_m` key of `src/fire_exposure/profiles.toml`, shared by every filter profile. The document says so and the test reads that key.
2. SRID registration. ADR 0003 says the SRID 9473 registration is pending an open question on story st-c012. `src/fire_exposure/sql/migrations/0001_base.sql` registers it in `spatial_ref_sys` and fails if the row is missing. The document follows the migration.
3. Mart comments. `src/fire_exposure/sql/migrations/1601_exposure_mart.sql` says `ref.static_heat_source` is empty until S28 and that a row needs one exposed building. The mask was built on 2026-11-23 (ops log, section 2026-11-23 Static heat-source mask built and mart recomputed), and migration `1701_abs_dwellings.sql` says it supersedes the one-building rule: a row now exists for a Postal Area with exposed buildings or exposed dwellings. The document follows both.
4. Published history. The site publishes `mart.exposure_current` (`src/fire_exposure/publish/sql/exposure_rows.sql`), so no published file carries first-reported figures, and the files named `data/history/YYYY-MM-DD.csv` hold current rows for one date. `mart.exposure_first_reported`, `mart.exposure_latest` and the history tables are database-only. The document says so.
5. Terra MODIS. The README limits list says NASA's notice has Terra MODIS observations ceasing on 2026-12-01. `src/fire_exposure/areas.toml` sets a date limit only for VIIRS_SNPP (until 2026-11-02) and none for MODIS, which covers both Terra and Aqua. The document reports the configuration and does not repeat the Terra notice. Story D6 (st-32a0) owns the README.
6. Type 2 and the mask. The docstring of `src/fire_exposure/heat_mask.py` (rule 5) says SP type 2 detections never trigger a mask. In `src/fire_exposure/sql/transforms/static_heat_cells.sql` every row, type 2 included, counts toward `min_days`, so a cell with only type 2 detections can be masked. The wording is ambiguous: the flag alone does not trigger a mask, and the count goes into `reason`. The document describes the SQL and says so.

### Findings for a separate story

- Non-spatial Postal Area codes. `ref.mesh_block.poa_code_2021` can be a code such as 9797 with no row in `ref.postal_area` (comment in `src/fire_exposure/sql/migrations/1301_abs_reference.sql`), and the 2026-11-22 load skipped 9494 and 9797. Nothing in `exposure_daily.sql` or the mart schema excludes such a code, so a row for it would reach the mart and the CSV files, and `src/fire_exposure/publish/sql/poa_features.sql` would give it a feature with a null geometry in `data/exposure_latest.geojson`. Known limits describes this as what the code allows. This story did not confirm it against data, because no recorded mart row carries such a code and there is no database access here. A separate story should check a loaded database and then decide whether to exclude, label or keep such rows.
- Views per key. `mart.exposure_first_reported` and `mart.exposure_latest` group by (date, profile, building version) and include every profile. `osm_monthly` loads a new building version on the 3rd, and the five-day lookback then recomputes recent dates under the new key from version 1. The first-reported view then shows a version 1 that was not reported on the day. The document gives the query for the figure reported on the day. A separate story could restrict the views to profile `default` and to the first building version of each date.

## Why

The README has a short section on the method and limits. It cannot hold the derivations, the history behaviour or the lineage of each published file, and a reader who arrives after the repository goes public has no one to ask.

- **A separate document, with the README staying short.** `docs/method.md` holds the full account and the README keeps its short version. Story D6 (st-32a0) links the two.
- **The test pins numbers to the config files.** The radii, SRID, filter-profile values and heat-mask thresholds are bullets in the document that the test compares with `src/fire_exposure/profiles.toml` and `src/fire_exposure/heat_mask.py`. A threshold change then fails the gate until the document is updated, so the document cannot go stale without notice.
- **The test also pins names and paths.** A table, view, link or repo path that the document cites must exist, and Lineage must name every published file in `src/fire_exposure/publish/site.py`, so a new published file fails the gate until the document traces it.
- **The code wins over older prose.** Where records disagree, the document follows the code and the list above says so.

Rejected:

- **Copying the README section and making it longer.** Two copies of the same rules would drift, and the README is meant to be read in a minute.
- **Quoting numbers without a test.** The thresholds are initial values that may be tuned, and an unpinned figure would be wrong the first time one changes.

The test does not check that the prose is right, only that the cited facts exist and match.

## How to check

```
uv run pytest -q tests/test_method_doc.py
```

Expected: every test passes. The file needs no database.

```
scripts/scan-identity
scripts/scan-identity --history
```

Expected: no output from either.

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: the full suite passes (it needs Colima and `scripts/db-up`, and is slow), and ruff and mypy report no errors.

To see the number check work, change `min_days` in the `[heat_mask]` table of `src/fire_exposure/profiles.toml` and run the first command again. `test_doc_numbers` names the section and the expected value. Undo the change.

## Likely questions

- **Why count distinct buildings and not building and hotspot pairs?** A building near several hotspots is one exposed building. The query in `src/fire_exposure/sql/transforms/exposure_daily.sql` finds the pairs with `ST_DWithin`, takes DISTINCT over (radius, building) and then counts per Postal Area. The pair form was chosen over a dissolved buffer for exactness and speed (`docs/decisions/0005-pair-form-exposure-query-over-dissolved-buffer.md`).
- **Why are dwellings weighted by area?** The ABS publishes dwellings per mesh block and not per building, so the figure is the dwellings times the share of the mesh block's area inside the union of the day's buffers. It assumes dwellings are spread evenly, which a large rural mesh block can break. The ratio of buildings to dwellings is not a measure of OSM completeness.
- **Why does the static mask use 16 days and 3 months?** They are initial values from the design (section 6), not a calibration. A 1 km cell is masked when some 365-day window holds detections on at least 16 distinct days across at least 3 calendar months (`[heat_mask]` in `src/fire_exposure/profiles.toml`, `src/fire_exposure/heat_mask.py`). The cell `-1490_-3684` stayed unmasked at 15 days. A change needs a reason in the walkthrough of the story that makes it.
- **What do reported and final mean?** Each compute of a date appends a version to `mart.exposure_history` only when the content hash differs. Version 1 is what was reported on the day (`mart.exposure_first_reported`) and the highest version is the final answer (`mart.exposure_latest`). A new version comes from changed inputs: a late NRT row inside the five-day lookback, an SP slice replacing an NRT slice, or a rebuilt mask. Both views are per (date, profile, building version) key and cover every profile, so the figure reported on the day is the earliest `computed_at` in `mart.exposure_history_version` for profile `default`. Both views are database-only.
- **Why EPSG:9473?** One equal-area metric CRS for storage and distance, so joins need no reprojection. The cost is a scale error of 0.9 percent at Perth and 1.4 percent at the northern edge of WA, about 140 m at 10 km, below the 375 m VIIRS pixel. See `docs/decisions/0003-epsg-9473-for-storage-and-distance.md`.
- **Why is SP type 2 kept?** Type 2 means other static land source. The MODIS user guide says it includes detections in urban land-cover pixels, which are exposure cases, and VIIRS SP files before May 2025 mislabelled type 2. Only types 1 and 3 are dropped (`sp_excluded_types` in `src/fire_exposure/profiles.toml`). The type 2 flag does not trigger a mask cell by itself, but type 2 detections count toward the distinct days like any other row, so a cell with only type 2 detections can be masked.
- **How do NRT and SP differ?** NRT is near real time and SP is standard processing, published two to five months after the detection. SP replaces NRT for a sensor-day, an NRT body never overwrites SP, and only SP rows carry a `type` (`src/fire_exposure/load/hotspots.py`, `src/fire_exposure/sources/firms.py`). A date can therefore change version when its SP data arrives.
