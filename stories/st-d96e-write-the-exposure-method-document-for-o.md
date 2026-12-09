---
id: st-d96e
title: Write the exposure method document for outside readers
type: chore
epic: st-7287
priority: P3
depends_on: [st-204e]
touches: [docs/method.md, tests/test_method_doc.py, docs/walkthroughs/69-method.md]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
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
