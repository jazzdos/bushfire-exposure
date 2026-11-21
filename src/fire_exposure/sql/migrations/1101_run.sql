-- meta.run is the run log: one row per pipeline run (daily, backfill, verify
-- or manual), with its status, the step that failed, row counts and the
-- environment it ran in.
--
-- postgis_version and proj_version come from postgis_full_version() and
-- postgis_proj_version() at run start, so the 4326 to 9473 transformation in
-- use is on record (design section 6).
--
-- meta.fetch_log.run_id and core.hotspot_slice.run_id are text columns that
-- hold str(run_id); they are not foreign keys to this table.
--
-- A run left 'running' by a crash is marked 'abandoned' by the next start.
-- counts holds step row counts and never exception text, which could carry a
-- secret.

CREATE TABLE meta.run (
    run_id uuid PRIMARY KEY,
    kind text NOT NULL CHECK (kind IN ('daily', 'backfill', 'verify', 'manual')),
    partition_date date,
    status text NOT NULL DEFAULT 'running'
        CHECK (status IN ('running', 'succeeded', 'failed', 'abandoned')),
    failed_step text,
    started_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    counts jsonb NOT NULL DEFAULT '{}'::jsonb,
    git_sha text,
    uv_lock_sha256 text,
    postgis_version text,
    proj_version text
);

CREATE INDEX run_status_started_at_idx ON meta.run (status, started_at);
