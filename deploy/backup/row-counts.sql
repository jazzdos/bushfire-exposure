-- Exact row count per base table in meta, core and mart, one "schema.table count"
-- line per table, ordered by name. Run with:
--   psql -At -F ' ' -v ON_ERROR_STOP=1 -f -
SELECT
    table_schema || '.' || table_name || ' '
    || (xpath(
        '/row/c/text()',
        query_to_xml(
            format('SELECT count(*) AS c FROM %I.%I', table_schema, table_name),
            false, true, ''
        )
    ))[1]::text
FROM information_schema.tables
WHERE table_type = 'BASE TABLE'
  AND table_schema IN ('meta', 'core', 'mart')
ORDER BY table_schema, table_name;
