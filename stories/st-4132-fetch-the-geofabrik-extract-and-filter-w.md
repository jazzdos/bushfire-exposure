---
id: st-4132
title: Fetch the Geofabrik extract and filter WA buildings
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-18e2, st-d487]
touches: [src/fire_exposure/sources/osm.py, src/fire_exposure/sql/migrations/14*, src/fire_exposure/cli/ref_fetch_osm.py, .github/**, data/SOURCES.md, tests/test_osm_fetch.py, tests/fixtures/osm/**, docs/walkthroughs/14-osm-fetch.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

- `src/fire_exposure/sources/osm.py`: resolve `https://download.geofabrik.de/australia-oceania/australia/australia-latest.osm.pbf` without downloading (on 2026-11-20 it answered 307 to a dated file, `australia-261119.osm.pbf`, 976,402,949 bytes; the old `australia-oceania/australia-latest.osm.pbf` path 308-redirects to it), then download the dated file (through `budget.py`, so `--yes` is needed) and `<dated name>.md5`. The `.md5` exists only for the dated name; the `-latest` `.md5` returns 404. Verify the md5; read the extract date from the downloaded file's `osmosis_replication_timestamp` header option (`osmium fileinfo -g header.option.osmosis_replication_timestamp`), raising `OsmHeaderError` when it is missing; `osmium extract --bbox` with the area bbox, then `osmium tags-filter` to `nwr/building` excluding `building=no`; land the filtered PBF under `raw/osm_buildings/<extract-date>/`.
- Migration: `ref.building_version` (version_id, extract_date, source_sha256, filtered_sha256, row_count null until S15 loads it). Fetching inserts one row.
- CLI: `fire-exposure ref fetch-osm [--yes]`.
- `osmium-tool` on lux: `brew install osmium-tool`, after reporting the download size in the walkthrough. Add it to the CI workflow setup. The image adds it in S23.
- Fixture: a small `.osm` XML with 6 buildings (2 closed ways, 1 multipolygon relation, 1 node, 1 `building=no`, 1 outside the bbox) plus 2 non-building ways that are not relation members, converted to PBF in the test with `osmium cat --output-header=osmosis_replication_timestamp=2026-11-19T20:21:22Z`. `tags-filter` also keeps objects the matches reference (the relation's member ways and every way's nodes).
- Tag caveats: `~/Documents/ZZ. Archive/Bushfire/scripts/20_exposure_assets.py`. Add the OSM row (ODbL, "© OpenStreetMap contributors") to `data/SOURCES.md`.

## Acceptance Criteria

- [ ] Without `--yes`, a fake 1 GB HEAD makes `fetch-osm` exit non-zero before downloading.
- [ ] With a fake opener that redirects `-latest` to a dated name, the client requests `<dated name>.md5`, never `australia-latest.osm.pbf.md5`.
- [ ] A wrong md5 raises `ChecksumMismatchError` and lands nothing.
- [ ] `osmium cat -f opl` on the filtered fixture contains the ids of the 4 expected buildings and none of: the `building=no` way, the out-of-bbox building, the 2 non-building ways.
- [ ] A fixture converted without the header option raises `OsmHeaderError`.
- [ ] A `ref.building_version` row records extract date 2026-11-19 from the fixture header (db test).
- [ ] `osmium --version` runs on lux, the CI workflow installs `osmium-tool`, and `actionlint` exits 0.
- [ ] `data/SOURCES.md` has an OSM row with licence ODbL.
- [ ] `docs/walkthroughs/14-osm-fetch.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
