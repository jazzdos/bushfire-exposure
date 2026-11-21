-- The newest daily run, with only the fields the status page shows.
SELECT partition_date, status, failed_step, started_at, finished_at
FROM meta.run
WHERE kind = 'daily'
ORDER BY started_at DESC, run_id DESC
LIMIT 1
