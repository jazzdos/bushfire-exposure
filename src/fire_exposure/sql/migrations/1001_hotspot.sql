-- Two tables hold FIRMS active-fire detections.
--
-- core.hotspot_slice has one row per (sensor, UTC date): which FIRMS product
-- (NRT or SP) the slice currently holds, the body checksum it came from, how
-- many rows it has and when it was loaded. The loader replaces a whole slice
-- at a time, so this row is the unit of idempotence.
--
-- core.hotspot has one row per detection. It carries no load-time column, so
-- reloading the same rows gives byte-identical rows; run_id and loaded_at live
-- on the slice row. The slice foreign key is deferred because the loader
-- inserts detections before it upserts the slice row.

CREATE TABLE core.hotspot_slice (
    sensor text NOT NULL CHECK (sensor <> ''),
    utc_date date NOT NULL,
    product text NOT NULL CHECK (product IN ('NRT', 'SP')),
    source text NOT NULL,
    version text NOT NULL CHECK (version <> ''),
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    row_count integer NOT NULL CHECK (row_count >= 0),
    run_id text,
    loaded_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (sensor, utc_date),
    CONSTRAINT hotspot_slice_source_check CHECK (source = sensor || '_' || product)
);

CREATE TABLE core.hotspot (
    hotspot_id text PRIMARY KEY CHECK (hotspot_id ~ '^[0-9a-f]{40}$'),
    sensor text NOT NULL,
    utc_date date NOT NULL,
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180),
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    acquired_at timestamptz NOT NULL,
    instrument text NOT NULL,
    satellite text NOT NULL,
    confidence text NOT NULL,
    confidence_pct double precision NOT NULL CHECK (confidence_pct BETWEEN 0 AND 100),
    frp double precision NOT NULL,
    scan double precision NOT NULL,
    track double precision NOT NULL,
    daynight text NOT NULL,
    version text NOT NULL,
    type smallint,
    geom geometry(Point, 9473) NOT NULL,
    CONSTRAINT hotspot_utc_date_check
        CHECK (utc_date = (acquired_at AT TIME ZONE 'UTC')::date),
    CONSTRAINT hotspot_slice_fkey FOREIGN KEY (sensor, utc_date)
        REFERENCES core.hotspot_slice (sensor, utc_date)
        DEFERRABLE INITIALLY DEFERRED
);

CREATE INDEX hotspot_geom_gist ON core.hotspot USING gist (geom);
CREATE INDEX hotspot_sensor_utc_date_idx ON core.hotspot (sensor, utc_date);
