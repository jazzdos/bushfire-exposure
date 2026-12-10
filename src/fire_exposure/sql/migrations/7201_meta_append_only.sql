-- Append-only enforcement for meta.fetch_log and meta.verify.
--
-- Both tables were described as append only in 0801_landing.sql and
-- 3001_verify.sql, but nothing enforced it. Enforcement is by triggers, not
-- REVOKE. The tests and the deployed stack connect as a superuser, which
-- REVOKE does not restrict, and triggers fire for a superuser. No code path
-- updates or deletes either table.
--
-- UPDATE, DELETE and TRUNCATE are refused, the same as mart.exposure_history
-- in 1801_exposure_history.sql. INSERT is unaffected.

CREATE FUNCTION meta.append_only_refuse() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'meta.% is append only', TG_TABLE_NAME;
END;
$$;

CREATE TRIGGER fetch_log_no_change
    BEFORE UPDATE OR DELETE ON meta.fetch_log
    FOR EACH ROW EXECUTE FUNCTION meta.append_only_refuse();

CREATE TRIGGER fetch_log_no_truncate
    BEFORE TRUNCATE ON meta.fetch_log
    FOR EACH STATEMENT EXECUTE FUNCTION meta.append_only_refuse();

CREATE TRIGGER verify_no_change
    BEFORE UPDATE OR DELETE ON meta.verify
    FOR EACH ROW EXECUTE FUNCTION meta.append_only_refuse();

CREATE TRIGGER verify_no_truncate
    BEFORE TRUNCATE ON meta.verify
    FOR EACH STATEMENT EXECUTE FUNCTION meta.append_only_refuse();
