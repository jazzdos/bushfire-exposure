-- Adds ABS dwellings and the OSM-buildings-per-dwelling ratio to the exposure
-- mart.
--
-- abs_dwellings_exposed is the sum over mesh blocks of dwellings times the
-- share of the mesh block's area inside the union of that day's buffers at the
-- radius (EPSG:9473). It assumes dwellings are spread evenly within a mesh
-- block.
--
-- osm_buildings_per_dwelling is buildings_exposed / abs_dwellings_exposed, NULL
-- when the denominator is 0. It is a ratio and not a completeness measure,
-- because OSM buildings include sheds and commercial buildings.
--
-- A row now exists for a Postal Area with exposed buildings or exposed
-- dwellings. This supersedes the 1601 comment that required one exposed
-- building.
--
-- The mart is derived, so existing rows are deleted and each date must be
-- recomputed with the exposure command.

DELETE FROM mart.exposure_daily;
DELETE FROM mart.exposure_computed;

ALTER TABLE mart.exposure_daily
    ADD COLUMN abs_dwellings_exposed double precision NOT NULL
        CHECK (abs_dwellings_exposed >= 0),
    ADD COLUMN osm_buildings_per_dwelling double precision
        CHECK (osm_buildings_per_dwelling >= 0);

CREATE OR REPLACE VIEW mart.exposure_current AS
SELECT d.utc_date, d.poa_code_2021, d.radius_m, d.building_version_id,
       d.filter_profile, d.buildings_exposed, d.hotspots,
       d.abs_dwellings_exposed, d.osm_buildings_per_dwelling
FROM mart.exposure_daily d
JOIN (
    SELECT DISTINCT ON (c.utc_date) c.utc_date, c.building_version_id
    FROM mart.exposure_computed c
    JOIN ref.building_version v ON v.version_id = c.building_version_id
    WHERE c.filter_profile = 'default'
    ORDER BY c.utc_date, v.extract_date DESC, v.version_id DESC
) cur ON cur.utc_date = d.utc_date AND cur.building_version_id = d.building_version_id
WHERE d.filter_profile = 'default';
