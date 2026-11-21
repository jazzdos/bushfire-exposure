-- Runs once, from /docker-entrypoint-initdb.d, when the postgis service
-- starts on an empty data directory. The image's own 10_postgis.sh runs
-- first. Schema and extensions come from `fire-exposure migrate`, not here.
CREATE DATABASE exposure;
CREATE DATABASE dagster;
