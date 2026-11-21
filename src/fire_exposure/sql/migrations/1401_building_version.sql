-- ref.building_version has one row per OSM extract that was fetched and
-- filtered: the extract date, the checksum of the source download and the
-- checksum of the filtered file derived from it.
--
-- row_count stays NULL until the loader (story S15) fills it after loading the
-- buildings. ref.building will be list-partitioned by version_id. The unique
-- (source_sha256, filtered_sha256) pair makes re-fetching the same extract
-- idempotent.

CREATE TABLE ref.building_version (
    version_id integer GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    extract_date date NOT NULL,
    source_sha256 text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    filtered_sha256 text NOT NULL CHECK (filtered_sha256 ~ '^[0-9a-f]{64}$'),
    row_count integer CHECK (row_count IS NULL OR row_count >= 0),
    fetched_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source_sha256, filtered_sha256)
);
