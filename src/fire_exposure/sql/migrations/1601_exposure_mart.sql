-- The exposure mart: buildings exposed to active fire per Postal Area and
-- radius, for one UTC date.
--
-- ref.static_heat_source is filled by S28 and empty until then. Under profile
-- default, every hotspot, NRT or SP, inside a cell is dropped (design section
-- 6).
--
-- mart.exposure_daily has one row per key. It has no timestamp or run id, so
-- the same inputs give byte-identical rows. S18 adds history. A row exists only
-- for a Postal Area with at least one exposed building at that radius (S17
-- widens this).
--
-- mart.exposure_computed records each (utc_date, filter_profile,
-- building_version_id) computed, including ones that wrote no rows.
--
-- mart.exposure_current gives one answer per date: profile default under the
-- newest building version computed for that date, ordered by extract_date then
-- version_id as in ref.building_current. Because it reads exposure_computed, a
-- newer version that found nothing hides the older rows.

CREATE TABLE ref.static_heat_source (
    cell_id text PRIMARY KEY CHECK (cell_id <> ''),
    geom geometry(Polygon, 9473) NOT NULL,
    reason text NOT NULL,
    built_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX static_heat_source_geom_gist ON ref.static_heat_source USING gist (geom);

CREATE TABLE mart.exposure_computed (
    utc_date date NOT NULL,
    filter_profile text NOT NULL CHECK (filter_profile <> ''),
    building_version_id integer NOT NULL REFERENCES ref.building_version (version_id),
    PRIMARY KEY (utc_date, filter_profile, building_version_id)
);

CREATE TABLE mart.exposure_daily (
    utc_date date NOT NULL,
    poa_code_2021 text NOT NULL CHECK (poa_code_2021 <> ''),
    radius_m integer NOT NULL CHECK (radius_m > 0),
    building_version_id integer NOT NULL,
    filter_profile text NOT NULL,
    buildings_exposed integer NOT NULL CHECK (buildings_exposed >= 0),
    hotspots integer NOT NULL CHECK (hotspots >= 0),
    PRIMARY KEY (utc_date, filter_profile, building_version_id, poa_code_2021, radius_m),
    CONSTRAINT exposure_daily_computed_fkey FOREIGN KEY (utc_date, filter_profile, building_version_id)
        REFERENCES mart.exposure_computed (utc_date, filter_profile, building_version_id)
);

CREATE VIEW mart.exposure_current AS
SELECT d.utc_date, d.poa_code_2021, d.radius_m, d.building_version_id,
       d.filter_profile, d.buildings_exposed, d.hotspots
FROM mart.exposure_daily d
JOIN (
    SELECT DISTINCT ON (c.utc_date) c.utc_date, c.building_version_id
    FROM mart.exposure_computed c
    JOIN ref.building_version v ON v.version_id = c.building_version_id
    WHERE c.filter_profile = 'default'
    ORDER BY c.utc_date, v.extract_date DESC, v.version_id DESC
) cur ON cur.utc_date = d.utc_date AND cur.building_version_id = d.building_version_id
WHERE d.filter_profile = 'default';
