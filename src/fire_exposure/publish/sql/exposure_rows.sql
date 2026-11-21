-- Every current exposure row, one per (utc_date, Postal Area, radius).
-- mart.exposure_current already picks profile default and the newest building
-- version for each date. Column order is the published CSV order.
SELECT utc_date, poa_code_2021, radius_m, buildings_exposed, hotspots,
       abs_dwellings_exposed, osm_buildings_per_dwelling, filter_profile,
       building_version_id
FROM mart.exposure_current
ORDER BY utc_date, poa_code_2021, radius_m
