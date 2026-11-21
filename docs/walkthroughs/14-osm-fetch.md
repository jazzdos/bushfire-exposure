# 14 OSM fetch

## What changed

- `src/fire_exposure/sources/osm.py` (new) holds the fetch.
  - `resolve_latest(opener=)` sends HEAD to `LATEST_URL` (`australia-latest.osm.pbf` on Geofabrik) without following redirects, reads the `Location`, and returns a frozen `Extract` (`url`, `md5_url`, `name`) for the dated file such as `australia-261119.osm.pbf`. It follows at most 3 hops and accepts only an https `download.geofabrik.de` URL whose name matches `australia-YYMMDD.osm.pbf`. Anything else raises `FetchError`.
  - `require_osmium()` finds `osmium` on the path or raises `OsmiumError`.
  - `download_file` streams a URL to a `.part` file in 1 MiB chunks, computing sha256 and md5 on the way, and renames it only when the transfer completes.
  - `read_extract_date` reads the `osmosis_replication_timestamp` header option with `osmium fileinfo`. A missing or unparseable value raises `OsmHeaderError`.
  - `clip_and_filter` runs `osmium extract --strategy=smart` on the area bbox, then `osmium tags-filter` with `nwr/building!=no`.
  - `fetch_osm(conn, *, extract, area, paths, get_opener, run_id=None)` fetches the `.md5` file, downloads the PBF to the interim tree, checks the md5, reads the extract date, filters, lands the filtered PBF with `store_raw`, logs it with `record_fetch` and inserts a `ref.building_version` row. It returns the `LandedFile` and the version id. A rerun with the same digests inserts nothing and returns the existing id.
- `src/fire_exposure/cli/ref_fetch_osm.py` (new) adds `fire-exposure ref fetch-osm [--yes] [--threshold-mb] [--dsn] [--area]`, built like `ref fetch-abs` with module-level `HEAD_OPENER` and `GET_OPENER` that tests replace. In order: the area check (`--area` defaults to `wa` and must be a key of the area table, otherwise the known keys are printed and the exit code is 2), the HEAD that resolves the dated name, the size estimate, the refusal over the threshold without `--yes` (exit 1, before any GET, database connection or osmium call), the DSN check (exit 2), the osmium check (exit 2), then the fetch. Fetch errors print the message and exit 1. The command prints the landed relative path and the version id.
- `src/fire_exposure/sql/migrations/1401_building_version.sql` (new) creates `ref.building_version`: `version_id`, `extract_date`, `source_sha256`, `filtered_sha256`, `row_count` (NULL for now) and `fetched_at`, unique on the two digests.
- `tests/fixtures/osm/buildings.osm` (new) is a hand-written XML fixture, and `tests/osm_helpers.py` (new) turns it into a PBF with a replication timestamp header (`make_pbf`) and lists the ids in a PBF (`opl_ids`). `tests/test_osm_fixture.py` checks the fixture.
- `.github/workflows/test.yml` gains an `osmium-tool` install step before the test step, and `tests/test_ci_config.py` checks the order.
- `data/SOURCES.md` has an `osm_buildings` row: ODbL, attribution "© OpenStreetMap contributors", with `retrieved` and `sha256` blank until S25.
- `tests/test_osm_fetch.py` (new) covers the resolver, md5 file parsing, the streaming download, the filter, the version row and the command. Fake openers stand in for the network and no test opens a socket. One test is marked `live` and is deselected by default.

## Why

- The `-latest` name moves. A HEAD that does not follow the redirect gives the dated name, and that name is what gets downloaded, checksummed and logged. The default `urllib` opener follows redirects, so the command uses its own opener that refuses them and reads the `Location` header.
- Geofabrik publishes `australia-YYMMDD.osm.pbf.md5` for the dated file only. The `.md5` beside `-latest` returns 404.
- `fire_exposure.http.fetch` holds the whole body in memory. The file is about 976 MB (976,402,949 bytes on 2026-11-20), so the PBF is streamed to disk. The small `.md5` file still goes through `fetch`.
- The size estimate and the `--yes` guard come from `budget.py`, the same as `ref fetch-abs`. The file is above the 200 MB default and above the 500 MB rule for luminosity, so the real run needs `--yes` and runs on luminosity.
- The extract date comes from the `osmosis_replication_timestamp` PBF header, not from the file name or the clock. The file name carries a day only, and the header is the replication time of the data.
- `osmium extract --strategy=smart` completes multipolygon relations, so the member ways of a building relation survive the clip. `tags-filter` with `nwr/building!=no` then keeps nodes, ways and relations that carry a `building` tag other than `no`, plus the objects they reference (member ways and nodes), so geometry can still be built.
- `landing.store_raw` names the directory from the extract date at stamp precision. The filtered PBF lands at `raw/osm_buildings/<header timestamp as YYYYMMDDTHHMMSSZ>/`, for example `raw/osm_buildings/20261119T202122Z/australia-261119.wa-buildings.osm.pbf`. The directory is the extract date at stamp precision.
- The osmium check runs before the download so a missing tool fails before 1 GB is transferred. `osmium-tool` is installed with brew on lux, and CI installs it with apt. The image adds it in S23.
- The real 976 MB download is not run in this story. It runs on luminosity with `--yes` in S25.

osmium-tool install on lux with `brew install osmium-tool`:

- Dry run reported `osmium-tool 1.19.1_1`, bottle download 711.8KB, installed size 2.8MB.
- Dependencies pulled: `icu4c@79` 79.1 (new, 88.6MB installed), `boost` 1.92.0_1 (new, 360.9MB installed). `lz4` was already present and was upgraded 1.10.0 to 1.11.1.
- `osmium --version` exits 0 and prints `osmium version 1.19.1`, `libosmium version 2.23.1`, with PBF compression types none, zlib and lz4.

## How to check

The db tests need the test server, so run `scripts/db-up` first.

```
scripts/db-up
uv run pytest -q tests/test_osm_fetch.py tests/test_ci_config.py tests/test_osm_fixture.py
```

Expected output:

```
..........................................                               [100%]
42 passed, 1 deselected in 13.68s
```

The deselected test is the `live` test. It sends a real HEAD request to Geofabrik, is not run by default and is never run on lux.

```
osmium --version
```

Expected output:

```
osmium version 1.19.1
libosmium version 2.23.1
Supported PBF compression types: none zlib lz4
```

```
actionlint .github/workflows/test.yml; echo rc=$?
scripts/scan-identity; echo rc=$?
```

Expected: `rc=0` after each, with no findings listed.

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected output:

```
All checks passed!
119 files already formatted
Success: no issues found in 20 source files
```

Show the command help:

```
uv run fire-exposure ref fetch-osm --help
```

Expected output:

```
 Usage: fire-exposure ref fetch-osm [OPTIONS]                                   
                                                                                
 Resolve the latest Australia extract, then land and log its buildings.         
                                                                                
╭─ Options ────────────────────────────────────────────────────────────────────╮
│ --yes                 <bool>   Allow a download above the size threshold.    │
│ --threshold-mb        <float>  Refuse to download above this many MB (1 MB = │
│                                1e6 B).                                       │
│                                [default: 200]                                │
│ --dsn                 <str>    PostgreSQL DSN; defaults to the               │
│                                FIRE_EXPOSURE_DSN env var.                    │
│                                [env var: FIRE_EXPOSURE_DSN]                  │
│ --area                <str>    Area key from the area table to clip to.      │
│                                [default: wa]                                 │
│ --help                <bool>   Show this message and exit.                   │
╰──────────────────────────────────────────────────────────────────────────────╯
```

Refusal with no network. The script replaces the module-level openers with a fake that redirects the `-latest` HEAD to the dated name, reports 976,402,949 bytes for it and records every GET:

```
env -u FIRE_EXPOSURE_DSN uv run python -c '
import email.message
import urllib.error
from typer.testing import CliRunner
from fire_exposure.cli import build_app, ref_fetch_osm

DATED = "https://download.geofabrik.de/australia-oceania/australia/australia-261119.osm.pbf"
calls = []

class Resp:
    status = 200
    headers = {"Content-Length": "976402949"}
    def __enter__(self):
        return self
    def __exit__(self, *exc):
        return None

def opener(target, timeout=60):
    method = getattr(target, "method", None) or "GET"
    url = getattr(target, "full_url", target)
    calls.append(method)
    if url.endswith("australia-latest.osm.pbf"):
        h = email.message.Message()
        h["Location"] = DATED
        raise urllib.error.HTTPError(url, 307, "redirect", h, None)
    return Resp()

ref_fetch_osm.HEAD_OPENER = opener
ref_fetch_osm.GET_OPENER = opener
r = CliRunner().invoke(build_app(), ["ref", "fetch-osm"])
print("exit code:", r.exit_code)
print(r.output)
print("GET calls:", calls.count("GET"))
'
```

Expected output:

```
exit code: 1
latest extract: australia-261119.osm.pbf
  https://download.geofabrik.de/australia-oceania/australia/australia-261119.osm.pbf  976.4 MB
estimated download 976.4 MB (threshold 200 MB)
refusing to download: over the threshold. Re-run with --yes to download.

GET calls: 0
```

The command exits before it reads a DSN, so no database is needed. The real download (`fire-exposure ref fetch-osm --yes`) and the `live` test (`-m live`) are never run on lux. The first real run happens on luminosity in S25.

## Likely questions

- Why not follow the redirect with `budget.head`? `budget.head` uses the default opener, which follows the redirect and reports the size of the dated file but loses its name. The dated name is needed for the md5 URL and for the log, so `resolve_latest` reads the redirect itself. The size HEAD then goes to the dated URL.
- Why md5 and not only sha256? Geofabrik publishes md5 only, so md5 is the check against the published file. The sha256 of the source is computed during the download and recorded in `ref.building_version`, with the sha256 of the filtered file, so a later run can tell whether the bytes changed. md5 is used here only as a transfer check, not as a security control.
- Why the smart strategy? The default simple strategy keeps the ways of a multipolygon relation only when they fall inside the bbox, so a building relation cut by the bbox edge loses members. Smart completes them. It needs a second pass over the input, which is acceptable for a one-off 1 GB file.
- Why is `row_count` NULL? The number of buildings is known only after the loader runs. S15 fills it.
- Is the `building=no` exclusion needed? `building=no` states that something is not a building, and the plain key filter `nwr/building` would keep it. The fixture has a way tagged `building=no` that must not appear in the output.
- Why does the fixture include non-building ways? They show what the filter must drop: a way with `building=no`, a way outside the WA bbox, a highway and a landuse way. An untagged way (`w103`) is the outer member of a relation and is kept only because the relation is kept. A fixture of buildings alone would pass with no filter at all.
- Why does the directory name look like `20261119T202122Z` and not `2026-11-19`? `store_raw` names directories by a timestamp stamp, and the header carries a time of day. The extract date in `ref.building_version` is the date part, 2026-11-19.
- What happens when the md5 does not match? The downloaded file is removed from the interim tree, the command prints the error and exits 1. Nothing is landed, logged or inserted.
