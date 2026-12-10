---
id: st-d96e
title: Write the exposure method document for outside readers
type: chore
epic: st-7287
priority: P3
depends_on: [st-204e]
touches: [docs/architecture.md, docs/method.md, docs/walkthroughs/19-checks.md, docs/walkthroughs/69-method.md, docs/walkthroughs/72-meta-append-only.md, src/fire_exposure/checks.py, src/fire_exposure/cli/check.py, src/fire_exposure/sql/migrations/7201_meta_append_only.sql, stories/st-32a0-refresh-the-readme-and-mark-the-2026-11.md, stories/st-6881-enforce-append-only-on-meta-fetch-log-an.md, stories/st-9797-correct-the-check-command-docstring-abou.md, stories/st-bad4-confirm-how-non-spatial-postal-area-code.md, stories/st-d8eb-check-the-first-reported-and-latest-view.md, stories/st-d96e-write-the-exposure-method-document-for-o.md, tests/test_meta_append_only.py, tests/test_method_doc.py]
exclusive: false
created: 2026-12-09
updated: 2026-12-10
---
# Write the exposure method document for outside readers

## Description

Story D4 of epic M8 (see the epic for the shared rules). Design: `docs/plans/2026-12-09-technical-docs-design.md` section 2.4 (on main after D1). Phase 2: the reader is someone who finds the repo after it goes public.

`docs/method.md` explains how the exposure figures are computed, in more depth than the README section "Exposure method and limits" (which stays as the short version and gets a link in story D6). Sources: `src/fire_exposure/exposure.py`, `src/fire_exposure/sql/transforms/`, `src/fire_exposure/heat_mask.py`, `src/fire_exposure/catchup.py`, `src/fire_exposure/profiles.toml`, `src/fire_exposure/areas.toml`, the migrations, ADRs 0003 and 0004, `docs/research/`, and the design doc section 6.

H2 sections in order: Summary, Inputs, Distance bands and buffers, Mesh blocks to postcodes, Buildings and dwellings, Static heat-source mask, Reported and final figures, Lineage, Known limits. Lineage traces each published file back through the `mart`, `core` and `ref` tables to the source; every table it names must exist in the migrations. Numbers (radii, thresholds, SRIDs) are quoted from the config files and cited by path.

## Acceptance Criteria

- [ ] `docs/method.md` has exactly the nine H2 headings above in order; `tests/test_method_doc.py` asserts it.
- [ ] Every `schema.name` table or view named in `docs/method.md` is created by a migration in `src/fire_exposure/sql/migrations/`; the test asserts it.
- [ ] The radii in Distance bands and buffers equal the `default` profile radii in `src/fire_exposure/profiles.toml`; the test reads the TOML and asserts it.
- [ ] `docs/method.md` links `docs/architecture.md` and ADRs 0003 and 0004; the test asserts the links resolve.
- [ ] `docs/walkthroughs/69-method.md` has the four walkthrough H2 headings.
- [ ] No em dash in the new files; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` and the lint gate pass.

## Implementation Plan

## Verified against the worktree (2026-12-10)

Prerequisites are present: `docs/architecture.md`, `tests/test_architecture_doc.py` (exports `relation_names`, `github_slug`, `sections`, `token`), `tests/test_runbooks.py` (exports `h2_sections`, `heading_slugs`, `links`, `resolve`, `code_texts`, `check_style`, `ops_log_slugs`), ADRs 0003 to 0009, `docs/research/` (four notes), and the design doc. Walkthroughs 66, 67 and 70 exist, so 69 is free. Sources read: `exposure.py`, `sql/transforms/exposure_daily.sql` and `static_heat_cells.sql`, `heat_mask.py`, `catchup.py`, `profiles.toml`, `areas.toml`, migrations 0001 to 3801, `publish/site.py`, `publish/sql/*.sql`, design section 6 and the data-model table in section 5.

Differences found between the story text and the code (go in the walkthrough, none is fixed here):
1. The story says "the `default` profile radii". In `src/fire_exposure/profiles.toml` the radii are the top-level key `radii_m = [1000, 5000, 10000]`, shared by every profile. `[profiles.default]` has no radii key. The test reads `load_config().radii_m`, which is the same list.
2. ADR 0003 says registering SRID 9473 in `spatial_ref_sys` is "pending an open question on story st-c012". `src/fire_exposure/sql/migrations/0001_base.sql` inserts the row and raises if it is missing. The code wins; method.md follows the migration.
3. The comment in `1601_exposure_mart.sql` says `ref.static_heat_source` "is filled by S28 and empty until then" and that a row needs one exposed building. The 1701 migration and the code supersede both; method.md follows the code.
4. The site publishes `mart.exposure_current` (`src/fire_exposure/publish/sql/exposure_rows.sql`), the current answer per date. No published file carries first-reported figures; `mart.exposure_first_reported` and `mart.exposure_latest` are database views only. This is a description, not a defect.
5. To verify and report if true (finding for a separate story, not a fix): `ref.mesh_block.poa_code_2021` can be a non-spatial code such as 9797 with no row in `ref.postal_area`; such rows would reach `mart.exposure_daily` and the CSV but have no polygon in the GeoJSON. Check `src/fire_exposure/publish/sql/poa_features.sql` and `src/fire_exposure/load/abs.py` before stating it; if it holds, record it under Known limits and in the walkthrough as a finding.

## Steps

### Batch 1, test first (TDD)

1. Create `tests/test_method_doc.py`. No database, pure functions that take text and return failure lists, plus mutation tests, in the style of `tests/test_runbooks.py`. It imports `relation_names` from `test_architecture_doc` and `check_style`, `code_texts`, `h2_sections`, `heading_slugs`, `links`, `resolve` from `test_runbooks`, `load_config` from `fire_exposure.exposure`, `CELL_SIZE_M`, `WINDOW_DAYS`, `load_heat_mask_config` from `fire_exposure.heat_mask`, and `LAYOUT_FILES` from `fire_exposure.publish.site`. It must fail now because `docs/method.md` does not exist. What each test proves:
   - headings: `docs/method.md` has exactly the nine H2 headings in order (swap, missing and extra heading samples fail).
   - relations: every `meta|core|ref|mart` `schema.name` token in the doc is in `relation_names()` (created by a migration); a misspelt name fails and is named in the message.
   - numbers: bullets of the form `- \`key\` = value` in named sections equal the config. Distance bands and buffers: `radii_m` equals `load_config().radii_m` and `srid` equals 9473. Inputs: `viirs_confidence`, `modis_min_confidence_pct` and `sp_excluded_types` equal the `default` profile. Static heat-source mask: `min_days` and `min_months` equal `load_heat_mask_config()`, `window_days` equals `WINDOW_DAYS`, `cell_size_m` equals `CELL_SIZE_M`. Each of those sections also cites `src/fire_exposure/profiles.toml` (the mask section also `src/fire_exposure/heat_mask.py`).
   - links: every relative link resolves to an existing file and, where it has a fragment, to an existing heading slug in that file; the doc links `architecture.md`, `decisions/0003-epsg-9473-for-storage-and-distance.md` and `decisions/0004-publish-per-postcode-aggregates-only.md`.
   - paths: every backticked repo path starting `src/`, `docs/`, `tests/`, `deploy/` or `scripts/` exists (a `*` is expanded with glob).
   - lineage: the Lineage section names every `data/` file in `LAYOUT_FILES` plus `data/history/`, and the tables `mart.exposure_current`, `mart.exposure_daily`, `core.hotspot`, `core.hotspot_slice`, `ref.building`, `ref.building_version`, `ref.mesh_block`, `ref.postal_area` and `ref.static_heat_source`.
   - style: `check_style` is empty for the doc and for the walkthrough (no em dash, IP other than 127.0.0.1, 12-digit number, home path or email); the walkthrough `docs/walkthroughs/69-method.md` has the four H2 headings in order.
   - mutation samples are derived from the real doc by `str.replace` or built from string fragments at runtime, never written literally.

### Batch 2, documents

2. Write `docs/method.md` with an H1 and the nine H2 headings in order (Summary, Inputs, Distance bands and buffers, Mesh blocks to postcodes, Buildings and dwellings, Static heat-source mask, Reported and final figures, Lineage, Known limits). Facts come from the code; each number is quoted from the config and the section cites the path. Links go to `architecture.md`, ADRs 0003 to 0006 (0005 pair form, 0006 same-id conflicts), ADR 0004 and the `docs/research/` notes.
3. Write `docs/walkthroughs/69-method.md` (H1 `# 69 Method`, then What changed, Why, How to check, Likely questions) with the disagreement list above and any finding from item 5.
4. Run `uv run pytest -q tests/test_method_doc.py`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `scripts/scan-identity` and `scripts/scan-identity --history`. The orchestrator runs the full gates once at the end and commits. No `README.md`, `docs/architecture.md`, `AGENTS.md` or source change; no luminosity contact; no pipeline command against a live database.

## Implementation Notes

- 2026-12-09T22:18:55.471Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-09T22:58:55.920Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-09T23:38:56.744Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T00:18:57.744Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T00:30:47.479Z: Committed 7586f90 on story/st-d96e. Build verification: 1722 passed, 1 skipped, 3 deselected; ruff, format and mypy clean. Filed two findings as stories (non-spatial POA codes; first-reported views after a building version change) and noted the README MODIS disagreement on st-32a0.
- 2026-12-10T00:58:58.717Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T01:39:00.621Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T02:19:02.202Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T02:59:03.792Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T03:39:04.873Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T04:19:06.298Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T04:59:07.387Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T05:39:08.178Z: Lease heartbeat: st-d96e work running in the orchestrator session.
- 2026-12-10T06:19:09.411Z: Lease heartbeat: st-d96e work running in the orchestrator session.
