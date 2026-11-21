# 12 ABS fetch

## What changed

- `src/fire_exposure/budget.py` (new) estimates a download before it starts.
  - `head(url, *, opener=None, timeout=60)` sends one HEAD request, with no retry, and returns a frozen `HeadResult` (`url`, `status`, `content_length`). `content_length` is None when the header is missing or is not a plain run of ASCII digits. A failed request raises `FetchError` whose message holds only the redacted URL and the HTTP status or exception type name.
  - `Estimate` is a frozen dataclass of per-URL sizes in bytes (None where unknown). `total_bytes` sums the known sizes, `unknown` lists the URLs with no size, `over(threshold_bytes)` is true when any size is unknown or the total is strictly greater than the threshold, and `report(threshold_mb)` renders one line per URL followed by the total line.
  - `estimate(urls, *, head=...)` runs `head` over every URL and returns an `Estimate`. The `head` argument is injectable so tests need no socket.
  - `DEFAULT_THRESHOLD_MB = 200` and `MB = 1_000_000`. Sizes are decimal MB.
- `src/fire_exposure/sources/abs.py` (new) pins four ABS 2021 downloads in `DATASETS` (a tuple of frozen `AbsDataset` with `dataset`, `url` and `filename`) and adds `fetch_abs`. The file name is the last URL segment, percent-decoded.

  | dataset | URL path under `https://www.abs.gov.au/` | approximate size |
  | --- | --- | --- |
  | `abs_mb_2021` | `statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip` | 217 MB |
  | `abs_poa_2021` | `statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip` | 53 MB |
  | `abs_mb_counts_2021` | `census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx` | 14 MB |
  | `abs_mb_poa_2021` | `statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/allocation-files/POA_2021_AUST.xlsx` | 18 MB |

  - `fetch_abs(conn, *, as_of, paths, get_opener, run_id=None)` takes each dataset in order, downloads it with `fire_exposure.http.fetch`, writes it with `store_raw` and logs it with `record_fetch` straight after it lands. It returns the list of `LandedFile`. One `as_of` serves all four files.
- `src/fire_exposure/cli/ref_fetch_abs.py` (new) adds `fire-exposure ref fetch-abs [--yes] [--threshold-mb] [--dsn]`. The module has `HEAD_OPENER` and `GET_OPENER`, both None by default (real urllib) and replaced by tests.
  - The command HEADs the four URLs and prints the report. If the estimate is over the threshold and `--yes` is not given, it prints a refusal that names `--yes` and exits 1. This happens before any GET and before any database connection.
  - A failed HEAD prints the error and exits 1.
  - Only after the size check does it require a DSN (`--dsn` or `FIRE_EXPOSURE_DSN`, exit 2 when absent). It then sets `as_of` to the run start in UTC at seconds precision, connects, calls `fetch_abs` and prints the relative path of each landed file.
  - The default threshold is 200 MB. A missing Content-Length counts as over. The real run needs `--yes` because the 302 MB total is above 200 MB.
- `data/SOURCES.md` has four new rows, one per dataset, with licence CC BY 4.0, the ABS as publisher and attribution required. The `retrieved` and `sha256` cells are blank until S25 fills them from the real download.
- `tests/test_budget.py` (15 tests) and `tests/test_abs_fetch.py` (8 tests, one marked `live`) cover the above. Fake openers stand in for the network, no test opens a socket, and the `live` test is deselected by default.

## Why

- The URLs pin ASGS Edition 3 (July 2021 to June 2026) and `/2021/` for the counts. ASGS Edition 4 (July 2026) is now the ABS latest release, but the Census 2021 counts belong to Edition 3 mesh blocks. Joining 2021 counts to Edition 4 mesh blocks would give wrong results. No link that follows the ABS latest release is used, so a later release cannot replace a file silently. A test checks the pins.
- Shapefiles were chosen because the only GeoPackages offered are bundles of 505 MB and 671 MB. The shapefile zips for mesh blocks and postal areas total about 270 MB.
- The real total is about 302 MB, over the 200 MB default, so the real run needs `--yes` or a higher `--threshold-mb`. The 500 MB rule for luminosity does not apply to this size. The real download is never run in tests.
- Size is read with HEAD and the refusal comes first. A run that is going to be refused then needs no database and makes no GET, so the guard can be checked with no network and no server.
- HEAD lives in `budget.py` because `http.py` is GET only and is left unchanged. The accu-tracker `budget.py` is only a pattern: estimate first, refuse over a cap unless `--yes`. Nothing is imported from it.
- Landing and logging happen file by file, so a failure part way through keeps what already landed and logged. `connect` returns an autocommit connection, so each log row is committed when it is written.
- Licence: ABS content is licensed under Creative Commons Attribution 4.0 International (CC BY 4.0), stated at https://www.abs.gov.au/website-privacy-copyright-and-disclaimer#copyright-and-creative-commons. That page says material obtained from the website is to be attributed to the department (ABS). The ASGS Edition 3 access-and-downloads page (https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads) has no licence statement of its own and relies on that site-wide page. Both pages are cited as the licence sources, verified 2026-11-21.

## How to check

The db tests need the test server, so run `scripts/db-up` first.

```
scripts/db-up
uv run pytest -q tests/test_budget.py tests/test_abs_fetch.py
```

Expected output:

```
......................                                                   [100%]
22 passed, 1 deselected in 2.18s
```

The deselected test is the `live` test. It sends real HEAD requests to the four URLs, is not run by default and is never run on lux.

```
uv run pytest -q
```

Expected: the whole suite passes. The last line was `327 passed, 2 deselected in 39.10s`.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected output:

```
All checks passed!
107 files already formatted
Success: no issues found in 16 source files
```

Show the command help:

```
uv run fire-exposure ref fetch-abs --help
```

Expected output:

```
 Usage: fire-exposure ref fetch-abs [OPTIONS]                                   
                                                                                
 Estimate the ABS 2021 download size, then land and log the files.              
                                                                                
╭─ Options ────────────────────────────────────────────────────────────────────╮
│ --yes                 <bool>   Allow a download above the size threshold.    │
│ --threshold-mb        <float>  Refuse to download above this many MB (1 MB = │
│                                1e6 B).                                       │
│                                [default: 200]                                │
│ --dsn                 <str>    PostgreSQL DSN; defaults to the               │
│                                FIRE_EXPOSURE_DSN env var.                    │
│                                [env var: FIRE_EXPOSURE_DSN]                  │
│ --help                <bool>   Show this message and exit.                   │
╰──────────────────────────────────────────────────────────────────────────────╯
```

Refusal with no network. The script replaces the module-level openers with a fake that answers HEAD from the sizes given as arguments and records every GET. Run it with sizes that total 300 MB:

```
uv run python -c '
import sys
from typer.testing import CliRunner
from fire_exposure.cli import build_app, ref_fetch_abs
from fire_exposure.sources import abs as abs_source

sizes = dict(zip((d.url for d in abs_source.DATASETS), sys.argv[1:], strict=True))
calls = []

class Resp:
    def __init__(self, length):
        self.status = 200
        self.headers = {} if length == "none" else {"Content-Length": length}
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return None

def opener(target, timeout):
    method = getattr(target, "method", None) or "GET"
    url = getattr(target, "full_url", target)
    calls.append(method)
    return Resp(sizes[url])

ref_fetch_abs.HEAD_OPENER = opener
ref_fetch_abs.GET_OPENER = opener
r = CliRunner().invoke(build_app(), ["ref", "fetch-abs"])
print("exit code:", r.exit_code)
print(r.output)
print("GET calls:", calls.count("GET"))
' 100000000 100000000 50000000 50000000
```

Expected output:

```
exit code: 1
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip  100.0 MB
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip  100.0 MB
  https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx  50.0 MB
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/allocation-files/POA_2021_AUST.xlsx  50.0 MB
estimated download 300.0 MB (threshold 200 MB)
refusing to download: over the threshold. Re-run with --yes to download.

GET calls: 0
```

The command exits before it reads a DSN, so no database is needed. Run the same script with the third size replaced by `none`, which stands for a missing Content-Length:

```
uv run python -c '<same script>' 100000000 100000000 none 50000000
```

Expected output: exit code 1, the same four lines except that the third reads `size unknown`, then the total line and the refusal, and 0 GET calls:

```
estimated download total unknown, counts as over the threshold of 200 MB
refusing to download: over the threshold. Re-run with --yes to download.
```

Print the pinned datasets:

```
uv run python -c '
from fire_exposure.sources import abs
for d in abs.DATASETS:
    print(d.dataset, d.filename, d.url, sep="\n  ")
'
```

Expected output:

```
abs_mb_2021
  MB_2021_AUST_SHP_GDA2020.zip
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip
abs_poa_2021
  POA_2021_AUST_GDA2020_SHP.zip
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip
abs_mb_counts_2021
  Mesh Block Counts, 2021.xlsx
  https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx
abs_mb_poa_2021
  POA_2021_AUST.xlsx
  https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads/allocation-files/POA_2021_AUST.xlsx
```

Check that no latest-release link is used:

```
grep -c latest-release src/fire_exposure/sources/abs.py
```

Expected output: `0`. grep exits with status 1 when the count is zero, which is normal here.

```
scripts/scan-identity; echo rc=$?
scripts/scan-history; echo rc=$?
```

Expected: `rc=0` after each, with no findings listed.

The real download (`fire-exposure ref fetch-abs --threshold-mb 350`) and the `live` test (`-m live`) are never run on lux. The first real run happens in S25.

## Likely questions

- Why 200 MB, and why decimal MB? The four files total about 302 MB, so the default is a cap that a deliberate full run clears with `--yes` or a higher `--threshold-mb`. `--yes` has no ceiling: it passes any estimate, and only the printed report shows the size. A mistyped URL fails at HEAD (404), not at the cap. For S25, use `--threshold-mb 350` instead of `--yes`, so a file that has grown is still refused. Decimal MB (1 MB = 1,000,000 bytes) matches the sizes the ABS and HTTP servers quote, and the code and the report use the same unit.
- Why does a missing size count as over? With no Content-Length the size of the download is unknown. Treating it as under the cap would start an unbounded download with no override, so it needs `--yes` like any other large run. The report line says `size unknown`.
- Why is HEAD in `budget.py` and not `http.py`? `http.py` is GET only, with retry and redaction built around that. Adding a method there would change a module other stories depend on. `budget.py` has its own single-shot HEAD, with no retry.
- Why shapefiles and not GeoPackages? The only GeoPackages are bundles of 505 MB and 671 MB. The shapefile zips for mesh blocks and postal areas are about 217 MB and 53 MB.
- Why pin Edition 3 when Edition 4 exists? Census 2021 counts are tied to Edition 3 mesh blocks. Edition 4 mesh blocks differ, so a join would mismatch. The pinned path also means a new release cannot change what the command fetches.
- What happens on a partial failure? Files that already landed stay on disk, and each was logged in `meta.fetch_log` right after it landed. The command prints the error and exits 1. A rerun gets a new `as_of`, so it lands fresh copies in new directories. A rerun that reuses the same `as_of` and gets different bytes raises `LandingConflictError`, and the earlier file is not touched.
- Why does the refusal need no database? The size check runs first and exits before the DSN is read. A refused run has not downloaded anything, so there is nothing to log.
- Why one `as_of` for all four files? They are one fetch run. Taking the time once at run start means the four directories share a stamp and the log rows group by it.
- Where does the licence come from? The site-wide ABS copyright page states CC BY 4.0 and asks for attribution to the ABS. The ASGS Edition 3 downloads page has no statement of its own and relies on it. Both are cited under Why, verified 2026-11-21.
- Why are `retrieved` and `sha256` blank in `data/SOURCES.md`? No real download has run yet. S25 does the first real fetch and fills both cells from the landed files and their sidecars.
