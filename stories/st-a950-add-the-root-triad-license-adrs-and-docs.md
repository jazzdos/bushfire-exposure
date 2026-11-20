---
id: st-a950
title: "Add the root triad, LICENSE, ADRs and docs tree"
type: chore
epic: st-6c8f
priority: P1
depends_on: []
touches: [AGENTS.md, CLAUDE.md, README.md, LICENSE, .gitignore, data/SOURCES.md, scripts/scan-identity, tests/test_scan_identity.py, docs/decisions/**, docs/handoffs/**, docs/research/**, docs/walkthroughs/README.md, docs/ops-log.md, docs/walkthroughs/02-*]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

STANDARDS section 6 requires AGENTS.md, CLAUDE.md and README.md; section 7 sets the ADR format; `~/Documents/standards/pillars/claude-md.md` governs AGENTS.md.

- `CLAUDE.md`: exactly the three header lines (`profile: research-code`, `status: active`, `standards: ~/Documents/standards/STANDARDS.md`), a blank line, then `@AGENTS.md`. Nothing else.
- `AGENTS.md`: purpose, status map (milestones M0 to M7 from design section 9), locked decisions (one line per ADR below), commands (`scripts/db-up`, the four gate commands), and the board conventions from epic E0.
- `README.md`: what, why, how to run so far, and a source licence table (NASA FIRMS, OSM ODbL, ABS CC BY 4.0, DEA Hotspots). S35 finishes it.
- `LICENSE`: MIT, copyright 2026 jazzdos.
- ADRs in `docs/decisions/`, each with Status, Context, Decision, Consequences and dated 2026-11-20: 0001 Dagster OSS over Airflow (design sections 2 and 12, including the Prefect acquisition risk), 0002 PostGIS with plain SQL and no dbt, 0003 EPSG:9473 for storage and distance, 0004 publish per-postcode aggregates only, under ODbL.
- Docs tree: `docs/handoffs/`, `docs/research/` (each with a `.gitkeep`), `docs/walkthroughs/README.md` defining the walkthrough note format, `docs/ops-log.md` with a heading only.
- `.gitignore`: replace `data/` with `data/*` and `!data/SOURCES.md` (swan-wetland-change pattern). Add `data/SOURCES.md` with the header row: dataset, URL (key removed), licence, attribution, crs, retrieved, sha256, redistribute_public.
- `scripts/scan-identity` (bash, `set -euo pipefail`): runs the STANDARDS section 5 command verbatim, then removes output lines whose match is exactly `127.0.0.1` or `0.0.0.0`; exits 1 when anything is left. Nothing else is allowlisted.

## Acceptance Criteria

- [ ] `head -3 CLAUDE.md` prints exactly the three header lines; the file has five lines and line 5 is `@AGENTS.md`.
- [ ] The first line of `LICENSE` is `MIT License`.
- [ ] `docs/decisions/0001-*.md` to `0004-*.md` exist; each contains `Status: accepted, 2026-11-20.` and H2 headings Context, Decision, Consequences.
- [ ] AGENTS.md lists one locked-decision line per ADR, each naming its ADR number.
- [ ] `git check-ignore -q data/raw/x` succeeds and `git check-ignore -q data/SOURCES.md` fails.
- [ ] `scripts/scan-identity` exits 0 and prints nothing.
- [ ] `tests/test_scan_identity.py` commits, in a temporary git repo, one file holding the loopback and any-address literals and one address from the RFC 5737 TEST-NET-1 range; the script prints only the TEST-NET-1 line and exits 1. The test builds every address at runtime by joining octets, so the tracked test file holds no dotted quad.
- [ ] `docs/walkthroughs/02-project-triad.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
