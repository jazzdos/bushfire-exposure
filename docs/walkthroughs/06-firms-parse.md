# FIRMS hotspot parser

## What changed

- New module `src/fire_exposure/sources/firms_parse.py`. It turns a NASA FIRMS area-API CSV body into typed hotspot rows. It uses only the stdlib `csv` module.
- Public names:
  - `parse_hotspots(source, text)` returns a list of `Hotspot` for one of the eight source names (VIIRS SNPP, NOAA-20 and NOAA-21, plus MODIS, each as NRT and SP).
  - `required_columns(source)` returns the header columns that source must carry.
  - `hotspot_id(...)` returns the dedupe key for a detection.
  - `Hotspot` is a frozen dataclass: lon, lat, acquired_at (UTC), instrument, satellite, confidence_pct, confidence_raw, frp, scan, track, daynight, version, type and hotspot_id.
  - `FirmsSchemaError` is raised when the header is missing or lacks required columns.
  - `FirmsRowError` is raised when a row value cannot be parsed or is out of range. The message names the CSV line and column.
- Tests are in `tests/test_firms_parse.py`. Fixtures are in `tests/fixtures/firms/`, with a README listing the provenance and row count of each file:
  - `viirs_noaa20_sp.csv` holds 20 rows of VIIRS_NOAA20_SP for 2019-10-01. It has the 15-column header including `type`, and the rows are verbatim from the archived source chunk.
  - `viirs_noaa20_nrt.csv` holds 20 rows of VIIRS_NOAA20_NRT for 2026-11-18. It is derived from the public 24h CSV. That public file has 13 columns, while the area API returns 14 for NRT. To match the API shape, the instrument column was inserted after `satellite`, the confidence words low/nominal/high were mapped to l/n/h, and the zero padding was stripped from `acq_time`.
  - `modis_sp.csv` holds 9 rows of MODIS_SP for 2016-01-07. It keeps only the MODIS brightness columns, and satellite is spelled Terra or Aqua.

## Why

- Columns are read by header name, never by position. If FIRMS reorders or widens the header, the parse still returns the same values instead of silently shifting data into the wrong fields.
- `hotspot_id` follows the formula in the archived Bushfire project (`ZZ. Archive/Bushfire/src/bushfire/detect/schema.py at a2ae14f`): sha1 over longitude and latitude rounded to five decimals, the UTC minute, the upper-cased instrument and the satellite. Using the same formula keeps ids comparable with the archived data.
- NRT rows have no `type` column, so `Hotspot.type` is None for NRT sources. SP sources require `type` and parse it as an integer.
- Each fixture covers a single UTC date. S10 (st-c3de) rejects rows from a date other than the partition it asked for, and the S09 (st-7f84) live test compares the real header against `required_columns`. A single-date file can be served as one partition body for both.

## How to check

Run the parser tests:

```
uv run pytest -q tests/test_firms_parse.py
```

Expect every test to pass with no failures, errors or skips.

Run the lint gate:

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expect ruff check to report no issues, ruff format to report all files already formatted, and mypy to report no errors.

## Likely questions

**Why is VIIRS confidence 25, 50 and 90?** The VIIRS 375 m product reports confidence as the classes l, n and h. FIRMS defines the classes, not percentages. The numbers 25, 50 and 90 are a convention carried over from the archived project. Only the ordering low < nominal < high matters to callers. The raw letter is kept in `confidence_raw`. MODIS confidence is already numeric and must lie in 0 to 100.

**Why is the satellite spelling not validated?** Sources spell it differently: N, N20 and N21 for VIIRS, and Terra, Aqua, T and A for MODIS. The value is kept as given and is part of `hotspot_id`, so a validation list would need to track every FIRMS spelling.

**Why is acq_time parsed as HHMM with 1 to 4 digits?** The area API drops leading zeros, so 01:53 arrives as 153 and 00:05 as 5. The parser pads to four digits, then rejects hours above 23 and minutes above 59.

**What happens on a missing column?** `FirmsSchemaError` is raised, naming every missing column in sorted order. Feeding an NRT header to an SP source is one way to see this, because `type` is reported missing. Text with no header at all also raises `FirmsSchemaError`.

**What happens on an empty but valid body?** A body with a header and no rows returns an empty list. The parser does not decide whether empty is acceptable. The caller does.

**Why the stdlib csv module?** The format is plain CSV and the parser needs nothing beyond header-keyed rows, so no new dependency is added.
