---
id: st-5d9c
title: Parse FIRMS area CSV into typed hotspot rows
type: feature
epic: st-dde4
priority: P1
depends_on: []
touches: [docs/walkthroughs/06-firms-parse.md, src/fire_exposure/sources/__init__.py, src/fire_exposure/sources/firms_parse.py, tests/fixtures/firms/README.md, tests/fixtures/firms/modis_sp.csv, tests/fixtures/firms/viirs_noaa20_nrt.csv, tests/fixtures/firms/viirs_noaa20_sp.csv, tests/test_firms_parse.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

`src/fire_exposure/sources/firms_parse.py`, standard-library `csv` only. For each FIRMS source name, the required columns (VIIRS and MODIS differ; SP adds `type`). Read columns by header name, never by position. Validate the header and raise `FirmsSchemaError` naming any missing column.

Produce frozen dataclass `Hotspot` rows: lon, lat, acquired_at (UTC datetime from `acq_date` plus `acq_time` HHMM, which may have 1 to 4 digits), instrument, satellite, confidence_pct (VIIRS `l`/`n`/`h` to 25/50/90; MODIS 0 to 100 as given), confidence_raw, frp, scan, track, daynight, version, type (SP only, else None) and `hotspot_id`. `hotspot_id` follows the archived formula exactly (sha1 of `lon|lat|YYYY-MM-DDTHH:MM|SENSOR|satellite` with lon and lat at 5 dp, `src/bushfire/detect/schema.py:111-126`) so ids stay comparable. Observed values: satellite `N` (S-NPP), `N20`, `N21`, and `T` or `A` for MODIS; version `2.0NRT` for NRT VIIRS and `2` for SP VIIRS.

Fixtures, each with a provenance line in `tests/fixtures/firms/README.md` giving its source file, row count and the single UTC `acq_date` all its rows share (later stories serve a fixture as one partition's body, and S10 rejects rows from another date):

- `viirs_noaa20_sp.csv`: about 20 rows (including at least one each of `type` 0, 2 and 3) cut from a real area-API SP pull in `~/Documents/ZZ. Archive/Bushfire/data/raw/firms/chunks/VIIRS_NOAA20_SP_*.csv`.
- `viirs_noaa20_nrt.csv`: the 14-column area-API NRT header from FIRMS's API tutorial (`https://firms.modaps.eosdis.nasa.gov/content/academy/data_api/firms_api_use.html`) with about 20 WA rows taken from the public NOAA-20 24h CSV, `instrument` set to `VIIRS`. S09's live test checks this header against a real response.
- `modis_sp.csv`: a few MODIS SP rows from `~/Documents/ZZ. Archive/Bushfire/data/reference/firms_waroona_2016.csv`, keeping only the MODIS columns.

Do not copy `~/Documents/ZZ. Archive/Bushfire/tests/fixtures/firms_waroona_sample.csv`: it is synthetic, puts `type` on NRT rows and dates NOAA-20 rows to 2016, before launch. Port the relevant cases from `tests/test_detect_schema.py`.

## Acceptance Criteria

- [ ] Parsing each fixture yields the row count stated in `tests/fixtures/firms/README.md`.
- [ ] A copy of the SP fixture with its columns reordered parses to the same `Hotspot` rows.
- [ ] A test pins the `hotspot_id` of the first fixture row to a literal 40-character hex string.
- [ ] Two rows whose lon and lat round to the same 5 dp values get the same `hotspot_id`, and two rows either side of a rounding boundary (115.123445 and 115.123455) get different ids.
- [ ] A header missing `frp` raises `FirmsSchemaError` whose message contains `frp`.
- [ ] VIIRS confidence `l`, `n`, `h` map to 25, 50, 90.
- [ ] `acq_time` values `5`, `105` and `1405` parse to 00:05, 01:05 and 14:05 UTC.
- [ ] SP rows carry `type` as an int and NRT rows carry `None`.
- [ ] `docs/walkthroughs/06-firms-parse.md` exists with the four walkthrough headings.

## Implementation Plan

## Verified facts (checked in the story worktree and sibling sources)

- Worktree `.worktrees/st-5d9c` (branch `story/st-5d9c`) is clean. It holds only `src/fire_exposure/__init__.py` (+ `py.typed`), `tests/test_smoke.py`, `pyproject.toml` (ruff E,F,I,B,UP, line 88; mypy strict on `src`; pytest `-m 'not live'`), `uv.lock`. No `sources/`, no `docs/walkthroughs/`, no `tests/fixtures/`. No prerequisite story has changed the tree. Dependencies are empty, so stdlib only fits.
- Archived formula (`ZZ. Archive/Bushfire/src/bushfire/detect/schema.py` lines 111-126, repo commit `a2ae14f`): parts = `f"{round(float(lon),5):.5f}"`, same for lat, time formatted `%Y-%m-%dT%H:%M` (UTC), `sensor.upper()`, `str(satellite)`; joined with `|`; `hashlib.sha1(...).hexdigest()`. Rounding check: `round(115.123445,5)` gives `115.12345` and `round(115.123455,5)` gives `115.12346`, so the boundary test in the story holds with this exact formula. VIIRS confidence map is `l`/`n`/`h` to 25/50/90 (case-insensitive); ported tests are in `tests/test_detect_schema.py` (confidence incl. case-insensitive, unknown category raises, id stable to the minute and discriminating).
- Archive SP chunks `ZZ. Archive/Bushfire/data/raw/firms/chunks/VIIRS_NOAA20_SP_*.csv` are real area-API pulls, 15 columns: `latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight,type`, `acq_time` unpadded (e.g. `252`), satellite `N20`, version `2`. Each chunk spans 5 dates. `VIIRS_NOAA20_SP_2019-10-01.csv` has date 2019-10-01 rows with `type` 0, 2 (29 rows) and 3 (2 rows).
- Archive `data/reference/firms_waroona_2016.csv` has a `_product` column and a union of VIIRS+MODIS columns. 293 `MODIS_SP` rows: satellite is spelled `Terra`/`Aqua` (not `T`/`A`), version `6.03`, `type` 0, confidence 0-100, columns `brightness`, `bright_t31`; `bright_ti4`/`bright_ti5` are empty. Dates 2016-01-06 to 2016-01-08 (Aqua 93 and Terra 57 rows on 2016-01-07). The parser must not validate satellite spelling; the README records the source spelling.
- FIRMS tutorial (fetched 2026-11-20): the area-API NRT VIIRS header is the 14 columns `latitude,longitude,bright_ti4,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_ti5,frp,daynight`, with `confidence` letters (`n`, `l`), `acq_time` unpadded (`1`, `631`), version `2.0NRT`. MODIS_NRT is `latitude,longitude,brightness,scan,track,acq_date,acq_time,satellite,instrument,confidence,version,bright_t31,frp,daynight` (area API has no `country_id`), version `6.1NRT`, satellite `Terra`.
- GOTCHA with the story's NRT fixture recipe: the public 24h CSV `https://firms.modaps.eosdis.nasa.gov/data/active_fire/noaa-20-viirs-c2/csv/J1_VIIRS_C2_Australia_NewZealand_24h.csv` (HTTP 200 from here) has 13 columns, NO `instrument` column, `acq_time` zero-padded (`0153`), and confidence spelled `low`/`nominal`/`high`. The fixture builder must therefore insert `instrument=VIIRS` after `satellite`, map `low/nominal/high` to `l/n/h`, and strip leading zeros from `acq_time` so rows match the area-API shape. Two UTC dates appear in the 24h file, so keep one date. About 3500 rows fall in a WA box, so 20 is easy. README must say the fixture is derived this way. (If the download fails, return blocked rather than inventing rows.)

## Design

`src/fire_exposure/sources/__init__.py`: module docstring only. `src/fire_exposure/sources/firms_parse.py` (stdlib `csv`, `hashlib`, `dataclasses`, `datetime`; mypy strict):

- `class FirmsSchemaError(ValueError)`; `class FirmsRowError(ValueError)` (bad value in a row, message carries the CSV line number and column).
- Source names supported: `VIIRS_SNPP_NRT`, `VIIRS_NOAA20_NRT`, `VIIRS_NOAA21_NRT`, `MODIS_NRT`, `VIIRS_SNPP_SP`, `VIIRS_NOAA20_SP`, `VIIRS_NOAA21_SP`, `MODIS_SP`; anything else raises `ValueError`. Family is `VIIRS` if name starts `VIIRS`, else `MODIS`; product is `SP` if name ends `_SP`, else `NRT`.
- `required_columns(source) -> tuple[str, ...]`: common `latitude, longitude, scan, track, acq_date, acq_time, satellite, instrument, confidence, version, frp, daynight`; VIIRS adds `bright_ti4, bright_ti5`; MODIS adds `brightness, bright_t31`; SP adds `type`. (The brightness columns are required as header contract, not stored on `Hotspot`.)
- `parse_hotspots(source: str, text: str) -> list[Hotspot]`: `csv.DictReader` over `text.splitlines()`; columns read by header name only; header validated before any row (missing columns sorted and all named in the `FirmsSchemaError` message; empty text gives `FirmsSchemaError` for no header); extra columns ignored; header-only body returns `[]`; blank lines skipped.
- `@dataclass(frozen=True, slots=True) class Hotspot`: `lon: float, lat: float, acquired_at: datetime (tz UTC), instrument: str, satellite: str, confidence_pct: float, confidence_raw: str, frp: float, scan: float, track: float, daynight: str, version: str, type: int | None, hotspot_id: str`.
- `acquired_at`: `acq_date` (ISO) plus `acq_time` as 1 to 4 digits, zero-padded to HHMM (`5` is 00:05, `105` is 01:05, `1405` is 14:05); reject non-digits, more than 4 digits, hour above 23 or minute above 59 with `FirmsRowError`.
- `confidence_pct`: VIIRS via `{"l":25.0,"n":50.0,"h":90.0}` (case-insensitive, strip), unknown category raises `FirmsRowError`; MODIS `float(raw)` must be within 0..100 else `FirmsRowError`. `confidence_raw` keeps the CSV string. Row `instrument.upper()` must equal the family or `FirmsRowError`.
- `type`: `int(raw)` for SP sources, always `None` for NRT (NRT headers have no `type` column).
- `hotspot_id(*, lon, lat, acquired_at, instrument, satellite) -> str`: exact archive formula (provenance comment `# Adapted from ZZ. Archive/Bushfire/src/bushfire/detect/schema.py at a2ae14f`, no absolute path). `acquired_at` is converted to UTC then formatted `%Y-%m-%dT%H:%M`; sensor is `instrument.upper()`.

## Steps

1. Fixtures + `tests/fixtures/firms/README.md` (batch 1). README is a machine-readable table (columns: File, Source name, Source, Rows, acq_date UTC) so a test can check counts and dates against it.
2. TDD the parser and `tests/test_firms_parse.py` (batch 2). Tests and what each proves: row count per fixture equals README (AC1); every fixture row's `acq_date` equals the README date and is a single date; reordered-columns copy of the SP fixture (built in-test by reversing header and fields with `csv`) parses equal to the original (AC2); first SP fixture row `hotspot_id` equals a pinned 40-hex literal, computed independently with plain `hashlib` and, if importable, cross-checked once by hand against the archive function (AC3); same 5-dp rounding gives same id and 115.123445 vs 115.123455 give different ids, plus the ported cases (id stable across seconds, lon change alters id, sensor case-insensitive, 40 chars) (AC4); header missing `frp` raises `FirmsSchemaError` containing `frp`, and a header missing two columns names both (AC5); `l/n/h` give 25/50/90, case-insensitive, unknown VIIRS category raises, MODIS `82` passes as 82, MODIS 101 raises (AC6); `acq_time` `5`, `105`, `1405` give 00:05, 01:05, 14:05 UTC, bad values raise (AC7); SP rows have `type` int with 0, 2 and 3 all present, NRT and MODIS-NRT-style rows give `None`, NRT version `2.0NRT`, SP VIIRS version `2`, satellite `N20` (AC8); `Hotspot` is frozen (assignment raises `FrozenInstanceError`); unknown source raises `ValueError`; header-only body returns `[]`; empty string raises `FirmsSchemaError`; MODIS fixture parses with `instrument == "MODIS"`, confidence as given and `type` int.
3. Walkthrough `docs/walkthroughs/06-firms-parse.md` with H2 sections `What changed`, `Why`, `How to check`, `Likely questions` (batch 3), then run all gates and commit.

## Hygiene constraints for every task
Never modify `ZZ. Archive/Bushfire` or `env-health`. No absolute home path, personal email, IP or ssh user in any tracked file (write provenance as `ZZ. Archive/Bushfire/...`). No MAP_KEY anywhere. Gates: `uv sync`, `uv run pytest -q`, `uv run ruff check && uv run ruff format --check && uv run mypy`. Scratch scripts and raw downloads go in the scratchpad directory, not the repo.

## Implementation Notes

## Questions
