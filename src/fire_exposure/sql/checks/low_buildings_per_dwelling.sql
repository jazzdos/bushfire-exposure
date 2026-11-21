-- OSM buildings per ABS dwelling exposed is a rough measure of OSM coverage. A
-- low ratio means OSM probably misses buildings in the exposed area. Returns
-- the date's mart.exposure_current rows with a ratio below min_ratio. A NULL
-- ratio, where no dwellings are exposed, is skipped.
SELECT poa_code_2021, radius_m, buildings_exposed, abs_dwellings_exposed,
       osm_buildings_per_dwelling
FROM mart.exposure_current
WHERE utc_date = %(utc_date)s::date
  AND osm_buildings_per_dwelling < %(min_ratio)s
ORDER BY poa_code_2021, radius_m;
