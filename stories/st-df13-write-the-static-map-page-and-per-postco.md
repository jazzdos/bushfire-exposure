---
id: st-df13
title: Write the static map page and per-postcode downloads
type: feature
epic: st-074d
priority: P2
depends_on: [st-c9f1, st-f4a6]
touches: [src/fire_exposure/publish/**, src/fire_exposure/cli/publish.py, tests/test_publish.py, docs/walkthroughs/31-site.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Design section 3 (item 5) and section 4 (Publishing). `fire-exposure publish --out DIR` writes:

- `index.html`: MapLibre GL JS from a pinned CDN version; a Postal Area choropleth of `buildings_exposed` for the latest date with a radius switch; a hotspots layer; dates shown in AWST; attribution for OSM (ODbL), NASA FIRMS and the ABS (CC BY 4.0). Layout reference: `~/Documents/ZZ. Archive/Bushfire/src/bushfire/warning/webmap.py`.
- `data/exposure_latest.csv`, `data/exposure_latest.geojson` (Postal Area polygons simplified for the web, EPSG:4326), `data/buffers_latest.geojson` (one dissolved buffer per radius around the latest date's passing hotspots, simplified, EPSG:4326, shown as a map layer) and `data/history/YYYY-MM-DD.csv`.
- All exposure rows come from `mart.exposure_current` (epic E3), so each date publishes one answer: profile `default` and the newest building version computed for it.
- `status.json` and `status.html`: last run, freshness, latest DEA verify result.

Columns are limited to aggregates: utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots, abs_dwellings_exposed, osm_buildings_per_dwelling, filter_profile, building_version_id.

## Acceptance Criteria

- [ ] Publishing from a seeded test database writes exactly the listed files (db test).
- [ ] The CSV header equals the listed columns in order.
- [ ] Every `exposure_latest.geojson` feature has `poa_code_2021` and the count properties, and all coordinates fall inside the extent of `ref.postal_area` transformed to EPSG:4326 (not the WA bbox: Postal Area 0872 crosses into the NT and SA) (db test).
- [ ] `buffers_latest.geojson` has one feature per configured radius, each with a `radius_m` property (db test).
- [ ] With rows for one date under two building versions, the CSV holds only the newer version's rows (db test).
- [ ] `index.html` contains `OpenStreetMap contributors`, `ODbL`, `NASA FIRMS` and `Australian Bureau of Statistics`.
- [ ] A test asserts no output file contains an `osm_id` key or a building geometry.
- [ ] Publishing twice from the same database gives byte-identical files (db test).
- [ ] `docs/walkthroughs/31-site.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
