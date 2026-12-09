# 65 Postal areas GeoJSON

## What changed

- `src/fire_exposure/publish/sql/postal_areas.sql`: one row per `ref.postal_area` row, ordered by `poa_code_2021`, with the outline simplified in EPSG:9473 at the tolerance passed in, transformed to EPSG:4326 and written as GeoJSON with 6 decimals.
- `src/fire_exposure/publish/queries.py`: `read_snapshot` runs that query with `tolerance_m` set from `POA_SIMPLIFY_M` (100 m) and stores the rows in `Snapshot.postal_areas`.
- `src/fire_exposure/publish/render.py`: `postal_areas_geojson` writes a FeatureCollection with one feature per row and the single property `poa_code_2021`.
- `src/fire_exposure/publish/site.py`: `data/postal_areas.geojson` is in `LAYOUT_FILES` and `build_files` writes it.
- `src/fire_exposure/s3.py`: `data/postal_areas.geojson` is in the short-cache names, so it uploads with `Cache-Control: public, max-age=60`, and `/data/postal_areas.geojson` is in `INVALIDATION_PATHS`, so each deploy invalidates it at CloudFront.
- Tests: `tests/test_publish.py` covers layout membership, the property set, ordering, coordinate precision, an area with no exposure rows and an empty mart. `tests/test_s3.py` and `tests/test_site_orchestration.py` pin the cache header and the invalidation list.
- Docs: `docs/walkthroughs/31-site.md` and `33-publish-s3.md` list the new file and the new invalidation path.

## Why

- **The consumer is arcgis-hub.** Its bushfire feed shows every WA Postal Area, not only those with exposure rows, so it needs all the outlines. `exposure_latest.geojson` carries outlines only for areas with exposure rows. The hub's live run waits for this file.
- **Keep the name `data/postal_areas.geojson`.** arcgis-hub already reads that path. A different name would break it, and a rename would need a change in the hub as well.
- **Short cache plus an exact invalidation path.** The file uses `max-age=60` like the other mutable data files. The default CloudFront behaviour uses the managed CachingOptimized policy, which honours the origin `max-age`, so edge staleness is bounded at 60 seconds without any change to `infra/cloudfront.tf`. The invalidation path is added so that a deploy refreshes the file at once. The existing `/data/*_latest.*` pattern does not match this name, and a wider `/data/*` pattern would also invalidate the history files, which are long-cached on purpose.
- **Rejected: a long cache like the history files.** The outlines change only when `ref.postal_area` is reloaded, but a reload would then show at the edge up to an hour late.
- **Licence.** The outlines are ABS ASGS data under CC BY 4.0 and carry no building data, so ADR 0004 holds.

## How to check

```
uv run pytest -q -k postal_areas
```

Expected: every selected test passes, with no failures. The tests that read the database need the test server, so run `scripts/db-up` first.

```
uv run pytest -q tests/test_s3.py tests/test_site_orchestration.py
```

Expected: every test passes. These pin the cache header and the invalidation list.

After the ship to luminosity, check the public site. Replace `$SITE` with the public site URL.

```
curl -s "$SITE/data/postal_areas.geojson" | python3 -c 'import json,sys; print(len(json.load(sys.stdin)["features"]))'
```

Expected: the feature count equals the row count in the database (AC4). It is 385 at the time of writing.

```
psql "$FIRE_EXPOSURE_DSN" -tAc 'SELECT count(*) FROM ref.postal_area'
```

Expected: the same number as the curl count.

```
curl -sI "$SITE/data/postal_areas.geojson" | grep -i -e content-type -e cache-control -e content-length
```

Expected: `content-type: application/geo+json`, `cache-control: public, max-age=60`, and a `content-length` to record as the file size. Note the size in the ship log. A very large size means the 100 m simplification is not taking effect.

## Likely questions

- **Why a separate file rather than more features in `exposure_latest.geojson`?** That file has one feature per Postal Area and radius, so adding outlines for areas with no rows would break its one-feature-per-CSV-row rule. The hub also wants every area whatever the date.
- **Why does the file list areas with no exposure?** The query reads `ref.postal_area` alone, with no join to the mart. An empty mart still gives every outline.
- **Why only `poa_code_2021` as a property?** The hub joins its own data on the code. Fewer properties keep the file small and avoid leaking counts that belong in the CSV.
- **Why is it in the short-cache names?** `cache_control_for` raises for a path it does not know, so the file has to be listed. Short cache also bounds how long a reload of `ref.postal_area` stays stale.
- **Does the edge honour `max-age=60`?** Yes. The default behaviour uses the managed CachingOptimized policy, which uses the origin `Cache-Control` within its minimum and maximum TTL. The invalidation path covers the case where 60 seconds is too slow.
