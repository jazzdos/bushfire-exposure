-- Base schema: PostGIS, the four project schemas and SRID 9473 (GDA2020 /
-- Australian Albers).
--
-- The srtext and proj4text literals below are copied byte for byte from
-- tests/conftest.py (EPSG_9473_SRTEXT and EPSG_9473_PROJ4TEXT) because SQL
-- cannot import them. Keep the two in step.

CREATE EXTENSION IF NOT EXISTS postgis;

CREATE SCHEMA IF NOT EXISTS meta;
CREATE SCHEMA IF NOT EXISTS core;
CREATE SCHEMA IF NOT EXISTS ref;
CREATE SCHEMA IF NOT EXISTS mart;

INSERT INTO spatial_ref_sys (srid, auth_name, auth_srid, srtext, proj4text)
VALUES (
    9473,
    'EPSG',
    9473,
    'PROJCS["GDA2020 / Australian Albers",GEOGCS["GDA2020",DATUM["Geocentric_Datum_of_Australia_2020",SPHEROID["GRS 1980",6378137,298.257222101,AUTHORITY["EPSG","7019"]],AUTHORITY["EPSG","1168"]],PRIMEM["Greenwich",0,AUTHORITY["EPSG","8901"]],UNIT["degree",0.0174532925199433,AUTHORITY["EPSG","9122"]],AUTHORITY["EPSG","7844"]],PROJECTION["Albers_Conic_Equal_Area"],PARAMETER["latitude_of_center",0],PARAMETER["longitude_of_center",132],PARAMETER["standard_parallel_1",-18],PARAMETER["standard_parallel_2",-36],PARAMETER["false_easting",0],PARAMETER["false_northing",0],UNIT["metre",1,AUTHORITY["EPSG","9001"]],AXIS["Easting",EAST],AXIS["Northing",NORTH],AUTHORITY["EPSG","9473"]]',
    '+proj=aea +lat_0=0 +lon_0=132 +lat_1=-18 +lat_2=-36 +x_0=0 +y_0=0 +ellps=GRS80 +units=m +no_defs'
) ON CONFLICT (srid) DO NOTHING;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM spatial_ref_sys WHERE srid = 9473) THEN
        RAISE EXCEPTION 'SRID 9473 is missing from spatial_ref_sys';
    END IF;
    IF ST_Transform(
        ST_SetSRID(ST_MakePoint(115.86, -31.95), 4326), 9473
    ) IS NULL THEN
        RAISE EXCEPTION 'ST_Transform from 4326 to 9473 returned NULL';
    END IF;
END
$$;
