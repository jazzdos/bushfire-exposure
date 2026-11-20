-- Raw landing log: one row per raw file, append only. Rows are inserted by
-- fire_exposure.landing.record_fetch and never updated or deleted.
-- as_of is the UTC fetch stamp YYYYMMDDTHHMMSSZ, the raw/<dataset>/<as_of>/
-- directory name. Its fixed width makes text order chronological.

CREATE TABLE meta.fetch_log (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    dataset text NOT NULL CHECK (dataset <> ''),
    as_of text NOT NULL CHECK (as_of ~ '^[0-9]{8}T[0-9]{6}Z$'),
    url_redacted text NOT NULL,
    path text NOT NULL,
    sha256 text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
    bytes bigint NOT NULL CHECK (bytes >= 0),
    fetched_at timestamptz NOT NULL DEFAULT now(),
    run_id text
);

CREATE INDEX fetch_log_dataset_as_of_idx
    ON meta.fetch_log (dataset, as_of, fetched_at);
