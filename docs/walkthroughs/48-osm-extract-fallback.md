# 48 OSM extract fallback

## What changed

- `src/fire_exposure/sources/osm.py`: new `resolve_served`, `Resolution`, `skip_reason`, `name_date` and `extract_for_name`, plus the constant `FALLBACK_DAYS = 7`. `resolve_latest` is unchanged.
  - `resolve_served` calls `resolve_latest`, then sends a HEAD for the `.osm.pbf` and then for its `.md5`, using the no-redirect opener. The latest target is probed first, then the dated names for 1 to 7 calendar days back, newest first. The first candidate whose pbf and md5 both answer 200 is used.
  - Only a 404 moves on to an older candidate. Any other status, and any network error, raises `FetchError` at once.
  - When it falls back it prints one line, for example `unserved extract: australia-261121.osm.pbf (HTTP 404); using australia-261120.osm.pbf`. When more than one file was unserved the files are joined with commas inside the same line. The shape is `unserved extract: <file> (HTTP 404); using <name>`.
  - When nothing is served it raises `FetchError` with `HEAD <latest url> failed: HTTP 404; no extract in the 7 days before <name> is served`.
  - `skip_reason` decides before any download whether the extract is already loaded. It skips in two cases, each with its own message, and both messages contain `nothing downloaded`:
    - The extract URL is already in `meta.fetch_log` for dataset `osm_buildings` and belongs to a loaded building version: `skipping <name>: already fetched; nothing downloaded`.
    - The date in the file name is at or below the newest `ref.building_version.extract_date`: `skipping <name>: not newer than the loaded building version (extract_date <date>); nothing downloaded`.
  - Only a finished load counts. A `ref.building_version` row whose `row_count` is still NULL means the fetch ran but the load did not, so it neither marks the extract as fetched nor sets the newest date, and a rerun fetches and loads again.
- `src/fire_exposure/cli/ref_fetch_osm.py`: uses `resolve_served` in place of `resolve_latest`, prints `latest extract: <name>` for what `-latest` pointed at, then the fallback line if there is one. The skip check runs after the osmium check and `connect`, before the download, and exits 0 with the skip message.
  - The new order is: area (exit 2), resolve (exit 1), estimate and size threshold (exit 1), DSN (exit 2), osmium (exit 2), connect, skip check (exit 0, nothing downloaded), `fetch_osm`.
  - Exit codes for every path that existed before are unchanged. The only new outcome is exit 0 on a skip.
- `src/fire_exposure/orchestration/steps.py`: `refresh_osm` resolves with `resolve_served` and checks the skip first, before the budget gate and the osmium check. On a skip it returns the report, the extract name and `None` as the load result. The fallback line is put at the front of the report when there is one.
- `src/fire_exposure/orchestration/definitions.py`: the `osm_buildings` asset materializes a skip with metadata `{'extract': name, 'action': 'skipped'}`. The run succeeds, so no run-failure alert is raised.
- `tests/test_osm_fetch.py`: fake-opener tests for the fallback order, the 404-only rule, the pbf and md5 probes on every candidate including the latest, the 7-day limit and its error text, the log line, the skip rule and both messages, and the CLI order and exit codes.
- `tests/test_orchestration.py`: a test that a skipped `refresh_osm` materializes `osm_buildings` with action `skipped`.
- `docs/walkthroughs/48-osm-extract-fallback.md`: this file. It has no board ref and no row in `docs/plans/2026-11-20-story-refs.md`.
- No migration. No change to the schema, `meta.fetch_log` or `ref.building_version`.
- The change reaches luminosity only at the next `deploy/ship.sh` from a main commit after merge. Nothing was shipped and no code ran on luminosity for this story. `osm_monthly` stays STOPPED. Turning it on is a separate story.

## Why

- The incident: on 2026-11-22 from about 06:24Z to at least 06:37Z (and still served again at 07:08:59Z) Geofabrik's `australia-latest.osm.pbf` redirected with a 307 to `australia-261121.osm.pbf`. That file returned 404 for HEAD, for a ranged GET and for its `.md5`, although the directory page listed it. `australia-261120.osm.pbf` returned 200 throughout. `ref fetch-osm` failed and downloaded nothing, and story st-83f8 waited and reran it. The `osm_monthly` schedule (cron `41 3 3 * *`) would have failed the same way and raised a run-failure alert.
- Only a 404 triggers a fallback because it is the one status that says this file is not served here. A 5xx, a 403 or a timeout says nothing about whether an older file would be fine, and it often means the whole host has a problem. Falling back on those would hide a real outage and could load an older extract for the wrong reason, so they fail at once as before.
- Both the pbf and the md5 are probed for every candidate, the latest included. The incident showed the md5 can be missing when the directory lists the file, and the download verifies the pbf against the md5, so a candidate with only one of the two would fail after the download had started. A HEAD on each is cheap and settles it before any bytes move. The latest target is probed the same way because the redirect alone proves nothing about what is served.
- The limit is 7 days. A Geofabrik extract is normally one day old, so one to two days back covers a publishing gap. A week is long enough to ride out a longer one and short enough that the loaded data is never silently stale. Past 7 days the run fails and raises the alert, which is the right signal.
- The schedule gets the same fallback because the failure was not specific to the CLI. The monthly job calls `steps.refresh_osm`, which would have resolved the same dead redirect, so both entry points use the one `resolve_served`.
- The skip rule is needed once a fallback exists. Falling back to an older file could otherwise download an extract older than, or the same as, the one already loaded. The header date of a file named D is D or D minus 1, because the data is stamped at the end of the previous day. A name date at or below the newest stored `extract_date` can therefore only be an older file or the same file, and is never fetched. A same-file case where the header is one day earlier than the name is caught by the fetch-log URL check, and the insert is idempotent on the digests anyway.
- A read-only check on luminosity on 2026-11-23 found `ref.building_version` holds one row, version 1, `extract_date` 2026-11-21, fetched 2026-11-22 07:18Z. Its `meta.fetch_log` URL is `.../australia-261121.osm.pbf` (as_of 20261121T212051Z). For the loaded extract the file name date and the PBF header date agree, so the stored `extract_date` and the name date compare cleanly.

## How to check

The tests alone. No test makes a live request: every probe goes through a fake opener, and nothing contacts Geofabrik or downloads an extract.

```
uv run pytest -q tests/test_osm_fetch.py
uv run pytest -q tests/test_osm_fetch.py tests/test_orchestration.py
```

The two gates, then the identity scan:

```
uv run pytest -q
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

The db-marked tests need Colima running and `scripts/db-up` run first. The full `uv run pytest -q` takes about 16 minutes.

`scripts/scan-identity` prints 6 lines, all in board files under `stories/` (st-445e, st-6527 four times and st-a4a6). It prints none in `docs/`, `src/` or `tests/`.

To see the skip rule's basis on luminosity with one read-only query (expect version 1 and `2026-11-21` as of 2026-11-23; the figure moves when a new extract loads):

```
echo "SELECT version_id, extract_date FROM ref.building_version ORDER BY version_id" | ssh luminosity 'docker exec -i -e PGOPTIONS=-cdefault_transaction_read_only=on fire-exposure-postgis-1 psql -U postgres -d exposure -At'
```

## Likely questions

- What if Geofabrik is down entirely? Every candidate is unserved or the first probe fails. If all eight answer 404 the run raises `FetchError` with the message above and the CLI exits 1. In the schedule the asset fails and the run-failure alert fires, as it does today. A network error or a non-404 status fails at once on the first candidate it hits.
- What if Geofabrik returns a 5xx for a probe? It fails at once with no fallback. A 5xx is not evidence about an older file, so the run stops, exits 1 on the CLI, and alerts in the schedule.
- Why does an over-threshold, up-to-date run still need `--yes` on the CLI? Existing tests fix the CLI gate order: the size estimate and threshold come before the DSN, osmium and connect steps, and the skip check needs a connection. So on the CLI an up-to-date extract that is over the threshold still needs `--yes` to reach the skip message. The scheduled step `refresh_osm` checks the skip before the budget gate, so it skips quietly without needing the flag.
- Why does the skip compare dates before the download? The PBF header date is only known after a download. The file name date is known from the HEAD alone, and since the header date is the name date or one day earlier, a name date at or below the stored `extract_date` can never be newer. Comparing first avoids downloading a file that cannot add anything.
- Could the skip hide a genuinely newer file? Only if its name date is at or below the stored date, which a newer extract cannot have. A newer file has a later name and passes the rule.
- What happens on the next ship? Nothing until `deploy/ship.sh` runs from a main commit after merge. From then on a dead `-latest` redirect falls back to the newest served day, and if that file is the one already loaded it is skipped with `nothing downloaded` and the run succeeds. `osm_monthly` stays STOPPED until a separate story turns it on.
