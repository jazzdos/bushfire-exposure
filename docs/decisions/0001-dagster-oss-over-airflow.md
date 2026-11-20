# 0001 Dagster OSS over Airflow

Status: accepted, 2026-11-20.

## Context

The pipeline runs daily, one run per UTC day, and must support backfills
over past days (the 2020-21 history load and re-requests when near-real-time
slices are replaced by standard-processing data). It runs on the shared host
luminosity: 4 CPU, 15 GiB RAM with about 10 GiB available, and 25 containers
already running.

The comparison recorded on 2026-11-20:

| Factor | Dagster OSS | Airflow 3.x |
| --- | --- | --- |
| Containers | Postgres, webserver, daemon, one per code location | api-server, scheduler, dag-processor, triggerer, worker, Redis, Postgres, init (LocalExecutor drops Redis and the worker) |
| Memory | No published minimum | Docker docs: at least 4 GB, ideally 8 GB |
| Daily partitions and backfill | Core model; single-run range backfills | Logical-date runs and `airflow backfill create`; asset partitions new in 3.2 (2026) and changed in 3.4 |
| Testing | `materialize()` in pytest | `dag.test()` |
| Auth | None; private network only | Built-in auth manager |
| Governance | Prefect acquisition announced 2026-07-13 | Apache Software Foundation |
| WA job ads (52 sampled) | 0 | 0 |

Neither tool appeared in the 52 sampled WA job ads, so job-market demand
does not separate them.

## Decision

Use Dagster OSS as a thin orchestration layer over a plain Python CLI. Each
command does the work; Dagster assets call the commands. One partition per
day, with backfills as the core model.

## Consequences

- Fewer containers and no published memory floor, which fits the shared
  host better than Airflow's 4 GB minimum.
- Tests call `materialize()` in pytest, so asset logic is tested without a
  running scheduler.
- Risk: Prefect announced its acquisition of Dagster Labs on 2026-07-13. The
  OSS project continues under its existing licence. The thin orchestration
  layer keeps a later switch to Airflow to one module and a compose file.
- Dagster OSS has no authentication, so the webserver stays on a private
  network and is never exposed publicly.
