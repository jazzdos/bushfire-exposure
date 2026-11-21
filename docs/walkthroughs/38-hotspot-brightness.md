# 38 Hotspot brightness

## What changed

- `src/fire_exposure/sources/firms_parse.py`: `Hotspot` gains `bright_ti4`, `bright_ti5`, `brightness` and `bright_t31`, each `float | None`, in kelvin as FIRMS gives them. They sit after `type` and before `hotspot_id`.
  - VIIRS rows fill `bright_ti4` and `bright_ti5` and leave the MODIS pair `None`. MODIS rows fill `brightness` and `bright_t31` and leave the VIIRS pair `None`.
  - Values parse with `_parse_float`, so a bad cell raises `FirmsRowError` naming the line and the column.
  - The `hotspot_id` inputs and the pinned id tests are unchanged. The header check already required these columns.
- `src/fire_exposure/sql/migrations/3801_hotspot_brightness.sql` adds the four columns to `core.hotspot` as nullable `double precision`, the type of `frp`. It also adds the constraint `hotspot_brightness_family_check`, which rejects a row that carries a value in both the VIIRS pair and the MODIS pair.
  - `1001_hotspot.sql` is applied and is not edited. The number 3801 follows the story numbering (this is story 38), and `discover_migrations` orders it after 1001.
- `src/fire_exposure/load/hotspots.py`: `copy_rows` stages, copies and inserts the four columns.
  - `validate_slice` compares every `Hotspot` field when it looks for duplicates, so it covers the new columns with no code change. A conflict that differs only in `bright_ti4` raises `DuplicateHotspotError` naming `bright_ti4`.
- Tests:
  - `tests/test_firms_parse.py` covers the VIIRS NRT and SP fixtures and the MODIS SP fixture, the bad-cell errors and the field order.
  - `tests/test_load_hotspots.py` covers a round trip for one VIIRS slice and one MODIS slice, a checksum that is stable on reload, the duplicate naming, the CHECK violation and the migration order.

## Why

- Design section 5 says `core.hotspot` keeps the raw FIRMS columns. The S10 walkthrough (`docs/walkthroughs/10-slice-replace.md`) recorded that the four brightness columns were absent, and Jarrod asked for this story at that walkthrough on 2026-11-21.
- A new migration adds the columns. Rejected: editing `1001_hotspot.sql`. An applied migration is never edited, and a database that already ran 1001 would not get the change.
- The columns are nullable and split by family. Rejected: four required columns. A VIIRS row has only `bright_ti4` and `bright_ti5`, and a MODIS row has only `brightness` and `bright_t31`, so each row leaves the other pair empty.
- The CHECK stops a row from mixing families. Rejected: relying on the parser alone. A later writer, or a hand-run insert, cannot then store a row that claims to be both VIIRS and MODIS.
- Values are stored as FIRMS gives them, in kelvin, with no conversion. Rejected: converting to Celsius on load. The raw value stays comparable with the source file and with any later FIRMS documentation.
- The missing pair is NULL. Rejected: sentinel zeros. A zero kelvin is not a measurement, and NULL cannot be averaged or compared by mistake.

## How to check

The db tests need the test server, so run `scripts/db-up` first. It prints nothing and exits 0 when the server is ready.

```
scripts/db-up
uv run pytest -q tests/test_firms_parse.py tests/test_load_hotspots.py tests/test_db_migrate.py
```

Expected: every test passes, with no failures and no skips.

```
uv run pytest -q
```

Expected: the whole suite passes. The one test marked `live` is deselected.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: ruff reports all checks passed and all files formatted, and mypy reports no issues.

```
scripts/scan-identity; echo rc=$?
```

Expected: `rc=0` with no findings listed.

```
git diff main -- src/fire_exposure/sql/migrations/1001_hotspot.sql
```

Expected: no output, which shows the applied migration was not edited.

## Likely questions

- Why does the CHECK allow a row with all four columns NULL? The columns are optional detail. The parser always fills one pair, but the table does not need to forbid rows that were loaded before this migration, which have all four NULL. The CHECK only forbids a value in both pairs.
- What does a blank or non-numeric cell do? `_parse_float` raises `FirmsRowError` naming the line and the column, and the body is refused before it reaches the loader.
- Does `hotspot_id` change? No. The id still hashes longitude, latitude, minute, instrument and satellite, and the pinned id tests are unchanged.
- Does a reload of the same body change the checksum? No. The columns are part of the row text that the checksum covers, and the same bytes give the same values, so the checksum is stable on reload. A test covers this for one VIIRS and one MODIS slice.
- Why does the 10-slice-replace walkthrough still say the columns are absent? It records the state at that story and is history, so it is not edited. This walkthrough records the change.
- Why one CHECK instead of per-sensor tables? Both families describe the same kind of detection, and the exposure steps read one table across sensors. Two tables would split every query. One CHECK keeps one table and still stops a mixed row.
- Does the brightness feed exposure yet? No. It is stored only. No query, mart or check reads these columns in this story.
