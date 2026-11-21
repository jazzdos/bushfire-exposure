---
id: st-d487
title: Fetch ABS 2021 boundary and count files with a size estimate
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-a950, st-c264, st-c36a]
touches: [data/SOURCES.md, docs/walkthroughs/12-abs-fetch.md, src/fire_exposure/budget.py, src/fire_exposure/cli/ref_fetch_abs.py, src/fire_exposure/sources/abs.py, tests/test_abs_fetch.py, tests/test_budget.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-21
---
## Description

- `src/fire_exposure/budget.py` (pattern: `~/Documents/accu-tracker/src/accu_tracker/budget.py`): HEAD each URL, sum Content-Length, print the estimate, and refuse to download above a threshold (default 200 MB) unless `--yes`. A missing size counts as over.
- `src/fire_exposure/sources/abs.py`: the four files below, checked 2026-11-20. ASGS Edition 4 (July 2026) is now the ABS "latest release", but Census 2021 counts belong to Edition 3 mesh blocks, so pin the Edition 3 and `/2021/` URLs and never use `latest-release` links. Base `https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads`. Bodies land through `landing.store_raw`.

  | Dataset | URL | Size |
  | --- | --- | --- |
  | `abs_mb_2021` | `<base>/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip` | about 217 MB |
  | `abs_poa_2021` | `<base>/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip` | about 53 MB |
  | `abs_mb_counts_2021` | `https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx` | about 14 MB |
  | `abs_mb_poa_2021` | `<base>/allocation-files/POA_2021_AUST.xlsx` | about 18 MB |

  The shapefiles are used because the only GeoPackages are 505 MB and 671 MB bundles.
- CLI: `fire-exposure ref fetch-abs [--yes]`.
- Add one row per ABS dataset to the tracked `data/SOURCES.md` (URL, licence, attribution; sha256 and retrieved stay blank until S25).
- Tests use the fake opener. Do not run the real download on lux.

## Acceptance Criteria

- [ ] With fake HEAD responses totalling 300 MB, `fetch-abs` without `--yes` exits non-zero before any GET and prints the estimate in MB.
- [ ] With `--yes`, each fake body lands under `raw/<dataset>/<as_of>/` and gets a `meta.fetch_log` row (db test).
- [ ] A missing Content-Length counts as over the threshold.
- [ ] `data/SOURCES.md` has one row for each of the four ABS datasets with URL, licence and attribution, and the walkthrough cites the ABS pages for the licence.
- [ ] No URL in `src/fire_exposure/sources/abs.py` contains `latest-release`.
- [ ] A live test (`live` marker) HEADs each real URL and expects HTTP 200.
- [ ] `docs/walkthroughs/12-abs-fetch.md` exists with the four walkthrough headings.

## Implementation Plan

# st-d487 plan: ABS 2021 fetch with size estimate

Verified against the worktree (cut from 37a0048): `http.fetch`, `landing.store_raw` and `record_fetch`, `config.Paths.from_env`, `cli.group`, `cli/migrate.py` (`--dsn` with envvar), `db.connect` and `migrate`, `source_register.read_rows`, `data/SOURCES.md` (8 columns, two FIRMS rows, closing note) and the pytest markers (`live` deselected by default, `db`) all match the story. `src/fire_exposure/cli/ref_fetch_abs.py`, `budget.py`, `sources/abs.py`, `tests/test_budget.py`, `tests/test_abs_fetch.py` and `docs/walkthroughs/12-abs-fetch.md` do not exist yet. No `ref` command exists yet, so `group(app, "ref")` creates it. Nothing in `http.py`, `landing.py`, `config.py`, `conftest.py`, `pyproject.toml` or `uv.lock` needs to change. The accu-tracker repo is never read for code or edited.

## Batch 1 (one task): code, SOURCES rows, tests

1. `src/fire_exposure/budget.py`
   - Constants `MB = 1_000_000` and `DEFAULT_THRESHOLD_MB = 200`.
   - Frozen dataclass `HeadResult(url, status, content_length: int | None)`.
   - `head(url, *, opener=None, timeout=60) -> HeadResult` sends `urllib.request.Request(url, method="HEAD")` through the opener (default `urllib.request.urlopen`) as `opener(request, timeout=timeout)`. It uses the response's `status` and `headers.get("Content-Length")`. `content_length` is None unless the header is a non-negative integer string. `urllib.error.HTTPError` (catch it before OSError) and `OSError` or `http.client.HTTPException` raise `http.FetchError` with message `HEAD <redact(url)> failed: HTTP <code>` or `... failed: <ExceptionTypeName>`, `from None`. No retry.
   - Frozen dataclass `Estimate(sizes: tuple[tuple[str, int | None], ...])` with properties `total_bytes` (sum of known sizes) and `unknown` (tuple of URLs with None). Method `over(threshold_bytes)` is true when anything is unknown or the total is greater than the threshold. Method `report(threshold_mb)` returns text: one line per URL, `redact(url)` plus `<n.n> MB` or `size unknown`, then either `estimated download 300.0 MB (threshold 200 MB)` or, with any unknown size, `estimated download total unknown, counts as over the threshold of 200 MB`. The threshold is formatted with `:g`.
   - `estimate(urls, *, head=head) -> Estimate`, where `head` is a callable `url -> HeadResult`.
2. `src/fire_exposure/sources/abs.py`
   - The module docstring and comments must not contain the string `latest-release` (AC5 greps the file text).
   - Frozen dataclass `AbsDataset(dataset, url, filename)`. `DATASETS` holds the four entries with the exact URLs from the story (the base written out in full via implicit string concatenation to respect the 88-column limit, the counts URL keeping `%20` and `%2C`). `filename` is `urllib.parse.unquote` of the last URL path segment, so the counts file is `Mesh Block Counts, 2021.xlsx`.
   - `fetch_abs(conn, *, as_of, paths, get_opener, run_id=None) -> list[LandedFile]` loops over `DATASETS`: `body = http.fetch(url, opener=get_opener)`, `landed = store_raw(dataset, as_of, filename, body, paths=paths)`, then `record_fetch(conn, url=url, landed=landed, run_id=run_id)`. Each file is logged right after landing, so a failure part way keeps the earlier rows.
3. `src/fire_exposure/cli/ref_fetch_abs.py`
   - Module-level `HEAD_OPENER` and `GET_OPENER` (None means urllib), read at call time so tests can monkeypatch them.
   - `register(app)` adds `fetch-abs` to `group(app, "ref")` with `--yes`, `--threshold-mb` (float, default `DEFAULT_THRESHOLD_MB`) and `--dsn` (envvar `FIRE_EXPOSURE_DSN`, default None).
   - Flow: HEAD all four URLs via `budget.estimate` and print `report` to stdout. A `FetchError` during HEAD prints the message to stderr and exits 1 with no GET. If `over(threshold)` and not `--yes`, print a refusal naming `--yes` and exit 1, before any GET and before any db connection. With `--yes` and no dsn, print an error and exit 2. Otherwise connect, `as_of = datetime.now(UTC).replace(microsecond=0)`, `Paths.from_env()`, call `fetch_abs`, echo each landed `relative_path`, and always close the connection. A `FetchError` or `LandingConflictError` during the run prints to stderr and exits 1.
4. `data/SOURCES.md`: add four rows after the two FIRMS rows, keeping the blank line and closing note. Columns: dataset, URL in backticks (identical to `abs.DATASETS`), `CC BY 4.0`, attribution (one product name per row, for example `Australian Bureau of Statistics, ASGS Edition 3, Mesh Blocks 2021`), crs (`EPSG:7844` for `abs_mb_2021` and `abs_poa_2021`, `n/a` for the two workbooks), retrieved blank, sha256 blank, `yes (with attribution)`. No pipe characters inside cells.
5. Tests (TDD, tests first)
   - `tests/test_budget.py` (pure, no socket): `head` returns the size from a fake Request response and None for a missing, non-numeric or negative header. It sends method HEAD. HTTPError and OSError become `FetchError` whose text holds no secret (use a URL with `?token=SECRET` and assert SECRET absent). `Estimate.total_bytes`, and `over` is false at exactly the threshold and true just above. AC3: one missing size with the rest tiny makes `over()` true and `report` says `size unknown` and total unknown. Report formatting shows `300.0 MB`.
   - `tests/test_abs_fetch.py`:
     - AC1: CliRunner on `build_app()` with the fake opener (HEAD sizes 100, 100 and 100 MB, plus a non-integer size such as 5 MB, scaled so the sum is exactly 300,000,000), no `--yes`: exit code non-zero, `300.0 MB` in output, `--yes` in output, zero recorded GET calls, no `--dsn` given.
     - AC3 CLI: one HEAD without Content-Length gives non-zero exit, `size unknown` in output, zero GETs.
     - A `--yes` under-threshold run is not needed; `--threshold-mb 1000` with 300 MB and no `--yes` proceeds only if dsn is given, so skip it.
     - A missing dsn with `--yes` exits 2 without a GET.
     - AC2 (`@pytest.mark.db`, takes `db_dsn`): `migrate(connect(db_dsn))`, `FIRE_EXPOSURE_DATA_ROOT=tmp_path`, run `fetch-abs --yes --dsn <db_dsn>` with distinct fake bodies per URL. Assert each body at `raw/<dataset>/<as_of>/<filename>` with sidecar, the single `as_of` directory name equals the `meta.fetch_log` `as_of` for all four rows, and `meta.fetch_log` has exactly 4 rows whose dataset, path, sha256 and bytes match the landed files and whose `url_redacted` equals the DATASETS URL.
     - AC4: `read_rows(REPO_ROOT / "data/SOURCES.md")` has exactly one row per ABS dataset name, URL (backticks stripped) equal to the `abs.DATASETS` URL, licence `CC BY 4.0`, non-empty attribution, empty retrieved and sha256. The FIRMS rows are still present.
     - AC5: `latest-release` is not in `abs.py` source text nor any DATASETS URL. Boundary and allocation URLs contain `edition-3-july-2021-june-2026`, the counts URL contains `/2021/`. Filenames are the four expected names. There are exactly four datasets with the expected names.
     - AC6: `@pytest.mark.live` test calling `budget.head` on each real URL with the default opener and expecting status 200. Never run.
   - The fake opener records `(method, url)`: for a `urllib.request.Request` the method is `get_method()` and the url `full_url`; for a plain str it is GET. HEAD responses expose `status` and `headers` (a dict); GET responses expose `read()`. Both are context managers.
6. Gates: `uv run pytest -q` (needs `scripts/db-up`), `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-history`. No commit.

## Batch 2 (one task): walkthrough

7. `docs/walkthroughs/12-abs-fetch.md`: first line `# 12 ABS fetch`, then exactly `## What changed`, `## Why`, `## How to check`, `## Likely questions`. Flat factual prose, no em or en dashes. The Why section cites both ABS pages for the licence and explains the Edition 3 and `/2021/` pin, the shapefile choice (GeoPackages are 505 MB and 671 MB bundles), the about 302 MB real total that always needs `--yes`, and that the HEAD logic lives in `budget.py` because `http.py` is GET only. How to check holds commands with outputs copied from real runs (pytest, gates, `fire-exposure ref fetch-abs --help`, a fake-opener refusal demo through CliRunner, scan-identity). Never run the real download or the live test.

## Implementation Notes

- 2026-11-21T00:17:10.461Z: Committed as 47287d0 on story/st-d487. build-flow run wf_064f776d-685 finished done: 327 passed, 2 deselected (live). At close: mypy clean (16 files), ruff check and format clean, 46 passed for test_budget, test_abs_fetch and test_source_register (db test included), walkthrough has the four H2s, no dashes and cites both ABS licence pages, no latest-release in abs.py, scan-identity and scan-history 0. AC map: AC1 test_over_threshold_refuses_without_yes; AC2 test_yes_downloads_lands_and_logs; AC3 test_unknown_size_counts_as_over and test_unknown_size_refuses_without_yes; AC4 test_sources_register_rows; AC5 test_pins; AC6 test_live_urls_resolve (live, not run); AC7 the walkthrough. Licence checked 2026-11-21 on the ABS copyright page: CC BY 4.0. The real total is about 302 MB, so the real run needs --yes.

## Questions
