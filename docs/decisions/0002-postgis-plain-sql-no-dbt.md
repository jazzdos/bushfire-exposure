# 0002 PostGIS with plain SQL, no dbt

Status: accepted, 2026-11-20.

## Context

The transforms are spatial joins and distance queries over buildings,
hotspots and postcode boundaries. dbt adds a layer between the SQL and the
database and has little native PostGIS support to offer. The project is the
first to give evidence for geospatial-framework competency C-14 (PostGIS
schema design), and a reviewer should see the schema and queries directly.
The accu-tracker project already shows dbt.

## Decision

Transforms are PostGIS SQL in numbered files, with migrations run by
Python. There is no dbt.

## Consequences

- Fewest layers between the code and the database, and the strongest
  PostGIS evidence for C-14.
- SQL lives in `src/fire_exposure/sql/`, with migrations and transforms in
  separate subdirectories.
- Migrations are numbered by story and never edited once applied. A change
  to applied schema is a new migration.
- Lineage, documentation generation and column-level tests that dbt would
  provide are not available; checks are written as SQL and run by Python.
