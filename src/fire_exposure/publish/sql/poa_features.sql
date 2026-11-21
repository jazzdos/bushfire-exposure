-- The latest date's current exposure rows joined to the Postal Area outline.
-- The outline is simplified in EPSG:9473 (tolerance_m, metres), then
-- transformed to EPSG:4326 and written as GeoJSON with 6 decimals. A Postal
-- Area with no ref.postal_area row gives a NULL geometry.
--
-- Parameters (psycopg named placeholders):
--   utc_date      the latest UTC date
--   tolerance_m   simplification tolerance in metres
SELECT c.utc_date, c.poa_code_2021, c.radius_m, c.buildings_exposed,
       c.hotspots, c.abs_dwellings_exposed, c.osm_buildings_per_dwelling,
       c.filter_profile, c.building_version_id,
       ST_AsGeoJSON(
           ST_Transform(
               ST_SimplifyPreserveTopology(
                   a.geom, %(tolerance_m)s::double precision),
               4326),
           6) AS geometry
FROM mart.exposure_current c
LEFT JOIN ref.postal_area a ON a.poa_code_2021 = c.poa_code_2021
WHERE c.utc_date = %(utc_date)s::date
ORDER BY c.poa_code_2021, c.radius_m
