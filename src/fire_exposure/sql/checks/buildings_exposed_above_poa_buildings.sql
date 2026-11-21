-- A Postal Area cannot have more exposed buildings than buildings. For the
-- date's mart rows, in every filter profile, this compares buildings_exposed
-- with the number of ref.building rows of the same version whose mesh block
-- belongs to the same Postal Area. Only versions that appear in the date's mart
-- rows are counted. A Postal Area with no buildings in the version counts as 0.
WITH daily AS (
    SELECT utc_date, filter_profile, building_version_id, poa_code_2021,
           radius_m, buildings_exposed
    FROM mart.exposure_daily
    WHERE utc_date = %(utc_date)s::date
),
poa_buildings AS (
    SELECT b.version_id, m.poa_code_2021, count(*) AS buildings
    FROM ref.building b
    JOIN ref.mesh_block m ON m.mb_code_2021 = b.mb_code_2021
    WHERE b.version_id IN (SELECT building_version_id FROM daily)
    GROUP BY b.version_id, m.poa_code_2021
)
SELECT d.utc_date, d.filter_profile, d.building_version_id, d.poa_code_2021,
       d.radius_m, d.buildings_exposed, p.buildings AS poa_buildings
FROM daily d
LEFT JOIN poa_buildings p
    ON p.version_id = d.building_version_id
   AND p.poa_code_2021 = d.poa_code_2021
WHERE d.buildings_exposed > coalesce(p.buildings, 0)
ORDER BY d.filter_profile, d.building_version_id, d.poa_code_2021, d.radius_m;
