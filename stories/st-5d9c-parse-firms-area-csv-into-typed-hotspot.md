---
id: st-5d9c
title: Parse FIRMS area CSV into typed hotspot rows
type: feature
epic: st-dde4
priority: P1
depends_on: []
touches: [src/fire_exposure/sources/__init__.py, src/fire_exposure/sources/firms_parse.py, tests/test_firms_parse.py, tests/fixtures/firms/**, docs/walkthroughs/06-*]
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

## Implementation Notes

## Questions
