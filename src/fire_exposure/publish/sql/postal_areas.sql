-- Every Postal Area outline in ref.postal_area, ordered by code. Each outline
-- is simplified in EPSG:9473 (tolerance_m, metres), then transformed to
-- EPSG:4326 and written as GeoJSON with 6 decimals.
--
-- Parameters (psycopg named placeholders):
--   tolerance_m   simplification tolerance in metres
SELECT poa_code_2021,
       ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(geom, %(tolerance_m)s::double precision), 4326), 6) AS geometry
FROM ref.postal_area
ORDER BY poa_code_2021
