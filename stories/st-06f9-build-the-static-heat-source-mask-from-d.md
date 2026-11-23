---
id: st-06f9
title: Build the static heat-source mask from detection history
type: feature
epic: st-1380
priority: P1
depends_on: [st-a4a6]
touches: [docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/28-heat-mask.md, src/fire_exposure/checks.toml, src/fire_exposure/cli/ref_build_heat_mask.py, src/fire_exposure/heat_mask.py, src/fire_exposure/orchestration/definitions.py, src/fire_exposure/orchestration/steps.py, src/fire_exposure/profiles.toml, src/fire_exposure/sql/transforms/static_heat_cells.sql, tests/test_checks.py, tests/test_cli_ref_build_heat_mask.py, tests/test_heat_mask.py, tests/test_orchestration.py]
exclusive: false
created: 2026-11-20
updated: 2026-11-23
---
## Description

Design section 6 (False positives). Rebuild `ref.static_heat_source` from history in `core.hotspot`: 1 km grid cells in EPSG:9473 with detections on at least 16 distinct UTC days in any 365-day window, spread over at least 3 calendar months, so one long fire does not mask its own cells. Both thresholds are initial values in `profiles.toml`, changed only with a reason stated in the walkthrough. The walkthrough reports, for each named industrial site (Alcoa Pinjarra alumina refinery, the Collie power stations, the Karratha gas plant), its coordinates and their source, its cell's highest distinct-day count in any 365-day window, its month spread and whether it is masked. Whether a given site reaches the thresholds is an empirical result, not a target.

Also reset the S19 advisory threshold for `osm_buildings_per_dwelling` in `checks.toml` to the 5th percentile of non-null values in `mart.exposure_current` over the S27 range, rounded down to 0.05, with the query in the walkthrough. SP `type = 2` counts go into the `reason` column as supporting evidence but never mask a cell on their own, because type 2 includes urban detections. Command `fire-exposure ref build-heat-mask` and a Dagster asset run after backfills. After rebuilding on luminosity, recompute the mart for the backfill range; history records the change.

## Acceptance Criteria

- [ ] A cell with detections on 20 days across 4 months is masked; a cell with 20 days inside 3 weeks, a cell with 3 days, and a cell with one SP `type = 2` detection are not (db tests).
- [ ] Under `default`, an NRT hotspot in a masked cell is excluded (db test).
- [ ] Rebuilding twice from the same history gives an identical mask checksum (db test).
- [ ] The walkthrough has the per-site table described above, produced by a query it shows, and every named site whose cell meets both thresholds is masked.
- [ ] `checks.toml` holds the reset ratio threshold, and the walkthrough shows the percentile query and its result.
- [ ] `docs/walkthroughs/28-heat-mask.md` exists with the four walkthrough headings.

## Implementation Plan

# Plan for st-06f9: static heat-source mask

Verified against the worktree `.worktrees/st-06f9` (HEAD c8309a6):

- `ref.static_heat_source` exists (1601 migration), is empty locally and on luminosity, and is already read by `sql/transforms/exposure_daily.sql`, `publish/sql/hotspots.sql` and `publish/sql/buffers.sql`. `profiles.toml` already has `apply_static_mask = true`. No migration is needed, so `2801_*.sql` is not created.
- `load_config()` in `exposure.py` ignores extra top-level tables, so a `[heat_mask]` table in `profiles.toml` is safe. `tests/test_exposure_config.py` already tests an extra `[heat_mask]` table.
- CLI modules are auto-discovered. `ref` subcommands use `group(app, "ref")` as in `cli/ref_load_osm.py`.
- Dagster: `orchestration/definitions.py` holds `ALL_ASSETS`, jobs and `defs`. Library SQL stays outside `orchestration/` (steps.py docstring).
- Luminosity (read-only checked): `core.hotspot` has 356916 rows over 370 dates (2020-07-01 to 2026-11-21); `ref.static_heat_source` has 0 rows; `mart.exposure_current` has 370 dates and 46512 non-null ratio rows. The design doc (section 6) already specifies the rule.
- `checks.toml` `low_buildings_per_dwelling.params.min_ratio = 0.3`; `tests/test_checks.py` EXPECTED pins that value and must change with it.

## Design decisions

- Cell = 1 km square of EPSG:9473. `ix = floor(ST_X/1000)`, `iy = floor(ST_Y/1000)`, `cell_id = ix::text || '_' || iy::text` (never `format()`, because psycopg would read `%s`). `geom = ST_MakeEnvelope(ix*1000, iy*1000, (ix+1)*1000, (iy+1)*1000, 9473)`.
- Rule, per cell, over all of `core.hotspot` (NRT and SP, every sensor, every type): take the distinct UTC days with at least one detection. A window starts on a detection day `d` and covers `[d, d+364]` (365 days). A window qualifies when it holds at least `min_days` distinct days AND those days fall in at least `min_months` distinct calendar months. Both conditions are judged on the same window, so one long fire cannot mask its own cells and a cell with 16 days in one year and 16 in another does not qualify. The cell is masked if any window qualifies. Starting windows only at detection days loses nothing.
- Thresholds `min_days = 16` and `min_months = 3` live in a `[heat_mask]` table in `profiles.toml`. Window length (365) and cell size (1000 m) are module constants.
- SP `type = 2` detections never trigger. They are counted per cell and written to the `reason` text only.
- One SQL file, `src/fire_exposure/sql/transforms/static_heat_cells.sql`, returns per-cell stats (including `masked`). The build is `INSERT ... SELECT ... WHERE masked` over that text. The per-site walkthrough query runs the same text on luminosity read-only, so the two cannot drift.
- Rebuild is one transaction under an advisory lock: delete all rows, insert the masked cells. `reason` has no timestamps. The checksum is the sha256 of `cell_id|ST_AsText(geom)|reason` lines ordered by `cell_id`, so two builds from the same history give the same checksum. `built_at` stays out of the checksum.
- Dagster: an unpartitioned `static_heat_source` asset with no deps, plus a `heat_mask_job`, no schedule. It runs after backfills. The `exposure_daily` deps are unchanged (the existing test pins them).
- Luminosity: nothing is shipped, migrated or written. The per-site table, the percentile and the check-failure counts come from SELECTs run in a read-only, always-rolled-back transaction in the code container, as st-38b3 did. The live rebuild and the mart recompute follow in an orchestrator-filed story after merge; the walkthrough says so.

## Steps

1. `src/fire_exposure/heat_mask.py` (new), `src/fire_exposure/sql/transforms/static_heat_cells.sql` (new), `src/fire_exposure/profiles.toml` (`[heat_mask]`), `tests/test_heat_mask.py` (new). Library: `load_heat_mask_config`, `build_heat_mask`, `mask_checksum`, `HeatMaskResult`. Tests prove the rule, the exclusion under `default`, determinism and config validation.
2. `src/fire_exposure/cli/ref_build_heat_mask.py` (new) and `tests/test_cli_ref_build_heat_mask.py` (new): `fire-exposure ref build-heat-mask`. Test proves the command builds the mask, prints the count and checksum, and fails cleanly without a DSN.
3. `src/fire_exposure/orchestration/steps.py` (`rebuild_heat_mask`, `tracked_run` day optional), `orchestration/definitions.py` (asset and job) and tests in `tests/test_orchestration.py`: proves the asset is registered unpartitioned and materializes against a db.
4. Luminosity evidence and walkthrough: coordinates of the named sites from cited public pages, the per-site table, the p5 percentile query, `checks.toml` reset (and `tests/test_checks.py` EXPECTED), `docs/walkthroughs/28-heat-mask.md` with the four headings, a one-line design-doc touch-up, then all gates.

## What each test proves

- Wide cell (20 days over 4 months) is masked. Short burst (20 days in 3 weeks), 3 days, a single SP type 2 detection, and 16 days split across two years are not masked.
- Many hotspots on a few days do not count as many days (distinct days).
- Masked NRT hotspot is excluded under `default` (via `compute_exposure`).
- Two rebuilds give the same checksum; a rebuild drops cells that no longer qualify.
- Type 2 count appears in `reason`.
- Config: packaged values are 16 and 3; bad values are rejected.
- Dagster: asset exists, unpartitioned, no deps, materializes.

## Implementation Notes

- 2026-11-23T00:00:23.836Z: Heartbeat 00:00Z: planning or build-flow in progress.
- 2026-11-23T00:40:24.049Z: Heartbeat 00:40Z: planning or build-flow in progress.
- 2026-11-23T01:20:24.260Z: Heartbeat 01:20Z: planning or build-flow in progress.
- 2026-11-23T02:00:24.456Z: Heartbeat 02:00Z: planning or build-flow in progress.

## Questions
