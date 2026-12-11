-- Constraints, views (plain and materialized) and sequences in meta, core and
-- mart, one "kind name dep" line per object, ordered. kind is constraint, view or
-- sequence. name is schema.table.constraint, or schema.object. dep is "ref" when
-- the object depends on schema ref (a foreign key to a ref table, or a view that
-- reads a ref relation directly or through other views), else "-". Run with:
--   psql -At -F ' ' -v ON_ERROR_STOP=1 -f -
WITH RECURSIVE ref_dep(oid) AS (
    SELECT c.oid
    FROM pg_class c
    JOIN pg_namespace n ON n.oid = c.relnamespace
    WHERE n.nspname = 'ref'
    UNION
    SELECT r.ev_class
    FROM ref_dep d
    JOIN pg_depend dep
        ON dep.classid = 'pg_rewrite'::regclass
       AND dep.refclassid = 'pg_class'::regclass
       AND dep.refobjid = d.oid
    JOIN pg_rewrite r ON r.oid = dep.objid
    WHERE r.ev_class <> d.oid
)
SELECT 'constraint' AS kind,
       n.nspname || '.' || c.relname || '.' || k.conname AS name,
       CASE WHEN k.confrelid IN (
                SELECT rc.oid FROM pg_class rc
                JOIN pg_namespace rn ON rn.oid = rc.relnamespace
                WHERE rn.nspname = 'ref')
            THEN 'ref' ELSE '-' END AS dep
FROM pg_constraint k
JOIN pg_class c ON c.oid = k.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('meta', 'core', 'mart')
  AND k.contype <> 'n'
UNION ALL
SELECT 'view',
       n.nspname || '.' || c.relname,
       CASE WHEN c.oid IN (SELECT oid FROM ref_dep) THEN 'ref' ELSE '-' END
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('meta', 'core', 'mart')
  AND c.relkind IN ('v', 'm')
UNION ALL
SELECT 'sequence',
       n.nspname || '.' || c.relname,
       '-'
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname IN ('meta', 'core', 'mart')
  AND c.relkind = 'S'
ORDER BY 1, 2;
