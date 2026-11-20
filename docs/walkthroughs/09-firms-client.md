# 09 FIRMS area client with NRT or SP routing

## What changed

- Added `src/fire_exposure/sources/firms.py`, the client for the NASA FIRMS area API and the data_availability endpoint. It uses `fire_exposure.http.fetch` for every request and `firms_parse.parse_hotspots` to check the body.
- Added `src/fire_exposure/areas.toml`, the packaged config of areas and sensors. Each sensor has optional inclusive `from` and `until` UTC dates. The WA entry has the bounding box 112.5, -35.5, 129.1, -13.5 and four sensors: VIIRS_SNPP (with `until = 2026-11-02`), VIIRS_NOAA20, VIIRS_NOAA21 and MODIS.
- Added two NASA FIRMS rows to `data/SOURCES.md`, one for the area API and one for data_availability. Their URLs use the placeholder `<MAP_KEY>`.
- Added fixtures under `tests/fixtures/firms/`: three observed error bodies, an unobserved `rate_limit.txt` and a synthetic `data_availability.csv`. `tests/fixtures/firms/README.md` says which is which.
- Added `tests/test_firms_client.py`. No test opens a socket except the live test, which is deselected by default.
- API in `firms.py`:
  - `area_url(key, source, bbox, day_range, start)` builds the area CSV URL. `day_range` is validated locally as an int from 1 to 5.
  - `availability(key, opener, cache_dir)` fetches the data_availability table. It is cached once per UTC day as a file in `cache_dir`.
  - `route(sensor, day, availability)` returns the SP source if it covers the day, else the NRT source if it does, else `None`.
  - `sensors_for(area_key, day)` returns the sensors of an area whose inclusive range covers the day. S-NPP is excluded from 2026-11-03.
  - `fetch_source_day(key, source, day, bbox, opener)` fetches one UTC day of one named source and validates the CSV.
  - `fetch_day(key, sensor, day, bbox, opener, *, availability)` routes then calls `fetch_source_day`.
  - `FirmsBody` is a frozen dataclass: `body` (raw bytes), `source`, `product` (`NRT` or `SP`), `url_redacted` and `transactions`.
  - Errors: `FirmsAuthError`, `FirmsRateLimited`, `FirmsRequestError`, `FirmsResponseError`, `FirmsTruncatedError` and `FirmsUnavailableError`, all subclasses of `FirmsError`. Any HTTP 401 or 403 whose body matches no known FIRMS text is a `FirmsAuthError`; any other unclassified failure stays a `FetchError`.
- Transaction cost is computed locally as `ceil(tiles * weight * day_range)`, where a tile is 60 by 60 degrees, VIIRS weight is 2 and MODIS weight is 0.5. For the WA box that is one tile, so a VIIRS day costs 2 and a MODIS day costs 1.
- Deviations from the story text: `fetch_day` takes a keyword argument `availability`, because routing needs it. `fetch_source_day` is an addition, so the live test can fetch one named source without calling availability.

## Why

SP and NRT are separate sources on FIRMS, and nothing on FIRMS's side replaces NRT with SP once SP arrives. The client therefore picks the source per sensor and day from data_availability, SP first. Replacing NRT rows with SP rows in storage is the job of S11 and S36. The archived pipeline kept the first row seen for a hotspot, which left NRT rows in place after SP existed. This client does not repeat that, because it does no merging at all.

FIRMS reports errors in two ways: as HTTP 400 or 401 with a plain-text body, and as HTTP 200 with a plain-text body. The client classifies by body text first. After that, an HTTP 429 is `FirmsRateLimited`, and an HTTP 401 or 403 is `FirmsAuthError` whatever its body, including an empty or unrecognised one. It still requires the first line of a good 200 body to be a CSV header with `latitude` and `longitude`. A 200 body that is neither is a `FirmsResponseError`.

A rejected key is never retried. Retrying only adds failed requests against the account, so the auth error is raised on the first response.

Sensors and areas live in `areas.toml` so that a new sensor, a retired sensor or a national area is a config change. S-NPP is bounded with `until` for the same reason.

## How to check

Run the client tests:

```
uv run pytest -q tests/test_firms_client.py
```

Expected: every test passes and one is deselected (the live test), for example `78 passed, 1 deselected`.

List the live test without running it:

```
uv run pytest --collect-only -q -m live
```

Expected: one line, `tests/test_firms_client.py::test_live_fetch_source_day_matches_fixture_header`, then a count of one test collected.

Run the full suite and the gates:

```
uv run pytest -q
uv run ruff check
uv run ruff format --check
uv run mypy
```

Expected: the suite passes with the live test deselected, `ruff check` reports `All checks passed!`, `ruff format --check` reports every file already formatted, and mypy reports no issues.

Check that no identity or secret text is tracked:

```
scripts/scan-identity
```

Expected: no output and exit status 0.

The live test is run by the owner, with the FIRMS key supplied to the process through `op run`. It makes two transactions (one VIIRS day over WA) and never calls data_availability. It is not run in this story's build or in CI.

## Likely questions

### Why validate DAY_RANGE locally?

FIRMS answers a bad day range with `Invalid day range. Expects [1..5].`, but only after a request that may count against the quota. A local check fails before any request and gives a clear error. The client only ever asks for one day, so the range is 1 in practice.

### Why does a header-only body need a trailing newline, and what is the risk?

A day with no hotspots should return a header and nothing else. The client treats a body that does not end in a newline as truncated. A real header-only body from FIRMS has not been observed. If FIRMS sends one without a final newline, a genuinely empty day would raise `FirmsTruncatedError`. The fixtures and tests assume the newline, and the first live empty day will confirm or refute that.

### Why is rate limiting classified by words, and why is it unobserved?

The real rate-limit body has not been seen, so `rate_limit.txt` is a guess. The client matches the words `limit` or `exceed` in a plain-text body, and treats HTTP 429 as rate limited too. If the real text uses other words it will surface as an unclassified `FirmsResponseError` or `FetchError`, not as a silent success.

### Why is availability cached by UTC date on disk?

The table changes about once a day and each fetch is a request. A file named for the UTC date means a second run on the same day reads the file, and a new day misses the cache by name with no expiry logic. An unreadable or malformed cache file is ignored and refetched.

### Why is S-NPP bounded in config?

S-NPP is bounded by `until = 2026-11-02` in `areas.toml`, inclusive, so `sensors_for` stops returning it from 2026-11-03. Changing the date is a config edit, not a code change.

### Why are transactions computed locally?

FIRMS has a transaction quota per key, and the cost depends on the box size, the sensor family and the day range. Computing it from the formula lets a caller budget a run before sending any request. The value is also stored on `FirmsBody`, so the run can record what each slice cost.

### What happens when the slice is unavailable versus empty?

Unavailable means no source covers the sensor on that day in the availability table. `fetch_day` raises `FirmsUnavailableError` and makes no request. Empty means a source covers the day but has no hotspots in the box. The client returns a header-only body, and the caller records zero rows.

### Why does an unclassified FetchError propagate?

A 401 or 403 never reaches this case: after text classification and the 429 rule it is raised as `FirmsAuthError` whatever its body. What propagates is a 500 after the retries, a timeout, or any other unclassified 4xx (for example a 404), which have no FIRMS meaning the client can name. Wrapping them in a FIRMS error type would claim more than is known, so the original `FetchError` is raised with its redacted message and status.
