-- Append-only history of the exposure mart.
--
-- Each distinct version of the mart for a (utc_date, filter_profile,
-- building_version_id) key is kept. compute_exposure appends a version in the
-- same transaction as the mart replace, and only when the content hash differs
-- from the latest version for the key, so a rerun on unchanged inputs adds
-- nothing. A change of inputs, such as an SP slice replacing an NRT slice,
-- adds the next version.
--
-- Hash rule: content_sha256 is the sha256, as lower-case hex, of the UTF-8 text
-- of the key's mart.exposure_daily rows. Each row is the record text of
-- (poa_code_2021, radius_m, buildings_exposed, hotspots, abs_dwellings_exposed,
-- osm_buildings_per_dwelling). Rows are joined with '|' in order of
-- poa_code_2021 then radius_m. An empty set hashes the empty string.
--
-- version_no starts at 1 for each key and rises by 1 per appended version.
--
-- mart.exposure_history_version holds one row per version, including a version
-- with zero rows. A recompute that finds nothing is therefore recorded, and
-- mart.exposure_latest stops showing the older rows for that key. This is the
-- same reason mart.exposure_computed exists for mart.exposure_current.
--
-- Append-only is enforced by triggers, not REVOKE. The tests and the deployed
-- stack connect as a superuser, which REVOKE does not restrict, and triggers
-- fire for a superuser. There is deliberately no foreign key to
-- mart.exposure_computed, so history survives a mart reset.
--
-- Views: mart.exposure_first_reported shows the version-1 rows, which is what
-- was reported on the day. mart.exposure_latest shows the highest version, the
-- final answer. Both take the version number from mart.exposure_history_version.

CREATE TABLE mart.exposure_history_version (
    utc_date date NOT NULL,
    filter_profile text NOT NULL CHECK (filter_profile <> ''),
    building_version_id integer NOT NULL
        REFERENCES ref.building_version (version_id),
    version_no integer NOT NULL CHECK (version_no >= 1),
    run_id uuid NOT NULL REFERENCES meta.run (run_id),
    computed_at timestamptz NOT NULL DEFAULT now(),
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    row_count integer NOT NULL CHECK (row_count >= 0),
    PRIMARY KEY (utc_date, filter_profile, building_version_id, version_no)
);

CREATE TABLE mart.exposure_history (
    utc_date date NOT NULL,
    poa_code_2021 text NOT NULL CHECK (poa_code_2021 <> ''),
    radius_m integer NOT NULL CHECK (radius_m > 0),
    building_version_id integer NOT NULL
        REFERENCES ref.building_version (version_id),
    filter_profile text NOT NULL,
    buildings_exposed integer NOT NULL CHECK (buildings_exposed >= 0),
    hotspots integer NOT NULL CHECK (hotspots >= 0),
    abs_dwellings_exposed double precision NOT NULL
        CHECK (abs_dwellings_exposed >= 0),
    osm_buildings_per_dwelling double precision
        CHECK (osm_buildings_per_dwelling >= 0),
    run_id uuid NOT NULL REFERENCES meta.run (run_id),
    computed_at timestamptz NOT NULL DEFAULT now(),
    version_no integer NOT NULL CHECK (version_no >= 1),
    content_sha256 text NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
    PRIMARY KEY (
        utc_date, filter_profile, building_version_id, version_no,
        poa_code_2021, radius_m
    ),
    FOREIGN KEY (utc_date, filter_profile, building_version_id, version_no)
        REFERENCES mart.exposure_history_version
);

CREATE FUNCTION mart.exposure_history_refuse() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'mart.% is append only', TG_TABLE_NAME;
END;
$$;

CREATE TRIGGER exposure_history_no_change
    BEFORE UPDATE OR DELETE ON mart.exposure_history
    FOR EACH ROW EXECUTE FUNCTION mart.exposure_history_refuse();

CREATE TRIGGER exposure_history_no_truncate
    BEFORE TRUNCATE ON mart.exposure_history
    FOR EACH STATEMENT EXECUTE FUNCTION mart.exposure_history_refuse();

CREATE TRIGGER exposure_history_version_no_change
    BEFORE UPDATE OR DELETE ON mart.exposure_history_version
    FOR EACH ROW EXECUTE FUNCTION mart.exposure_history_refuse();

CREATE TRIGGER exposure_history_version_no_truncate
    BEFORE TRUNCATE ON mart.exposure_history_version
    FOR EACH STATEMENT EXECUTE FUNCTION mart.exposure_history_refuse();

CREATE VIEW mart.exposure_first_reported AS
SELECT h.*
FROM mart.exposure_history h
JOIN (
    SELECT utc_date, filter_profile, building_version_id,
           min(version_no) AS version_no
    FROM mart.exposure_history_version
    GROUP BY utc_date, filter_profile, building_version_id
) v USING (utc_date, filter_profile, building_version_id, version_no);

CREATE VIEW mart.exposure_latest AS
SELECT h.*
FROM mart.exposure_history h
JOIN (
    SELECT utc_date, filter_profile, building_version_id,
           max(version_no) AS version_no
    FROM mart.exposure_history_version
    GROUP BY utc_date, filter_profile, building_version_id
) v USING (utc_date, filter_profile, building_version_id, version_no);
