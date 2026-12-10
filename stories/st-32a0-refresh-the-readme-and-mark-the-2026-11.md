---
id: st-32a0
title: Refresh the README and mark the 2026-11-20 design as the original plan
type: chore
epic: st-7287
priority: P3
depends_on: [st-6ad4, st-d96e, st-35a7]
touches: [README.md, tests/test_readme_links.py, docs/plans/2026-11-20-bushfire-exposure-design.md, AGENTS.md, docs/walkthroughs/71-readme-refresh.md]
exclusive: false
created: 2026-12-09
updated: 2026-12-10
---
# Refresh the README and mark the 2026-11-20 design as the original plan

## Description

Story D6 of epic M8 (see the epic for the shared rules). Design: `docs/plans/2026-12-09-technical-docs-design.md` section 2.4. Runs after D2 (runbooks), D4 (`docs/method.md`) and D5 (ADRs 0005 to 0009).

`README.md`: add an `## Operations` section (placed before `## Decisions`) that links `docs/architecture.md`, `docs/runbooks/` and `docs/ops-log.md` in a few sentences; link `docs/method.md` from "Exposure method and limits"; list ADRs 0001 to 0009 in Decisions; fix stale lines (st-970e is done, see walkthrough 54). `tests/test_readme_links.py` pins the README H2 headings in order, so update its expected list and keep every other check in it. The screenshot and run commands are unchanged.

`docs/plans/2026-11-20-bushfire-exposure-design.md`: add a banner directly under its H1 saying it is the original plan of 2026-11-20 and linking `docs/architecture.md` for the current state. Change nothing else in the file (`tests/test_deploy_config.py` reads it).

`AGENTS.md`: list ADRs 0005 to 0009 under Locked decisions, and point the Purpose paragraph to `docs/architecture.md` for the current state next to the design doc.

## Acceptance Criteria

- [ ] `README.md` has an `## Operations` H2 before `## Decisions` that links `docs/architecture.md`, `docs/runbooks/` and `docs/ops-log.md`; `tests/test_readme_links.py` asserts the updated heading order and the links resolve.
- [ ] `README.md` links `docs/method.md` and all nine ADRs 0001 to 0009; the test asserts it.
- [ ] `README.md` no longer describes st-970e as a follow-up.
- [ ] `git diff main -- docs/plans/2026-11-20-bushfire-exposure-design.md` shows only added lines, directly under the H1, and they link `docs/architecture.md`; a test asserts the banner text and link.
- [ ] `AGENTS.md` lists ADRs 0005 to 0009 under Locked decisions and links `docs/architecture.md` in Purpose; a test asserts it.
- [ ] `docs/walkthroughs/71-readme-refresh.md` has the four walkthrough H2 headings.
- [ ] `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` and the lint gate pass.

## Implementation Notes

- 2026-12-10T00:30:47.125Z: From st-d96e walkthrough 69: the README says Terra MODIS has ceased, but src/fire_exposure/areas.toml sets no MODIS limit. The README refresh (D6) should follow the code; docs/method.md (merged with st-d96e) has the current wording.
