---
id: st-35a7
title: Record ADRs 0005 to 0009 for decisions taken after the design
type: chore
epic: st-7287
priority: P3
depends_on: [st-204e]
touches: [docs/decisions/**, tests/test_adrs.py, docs/walkthroughs/70-adrs.md]
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---
# Record ADRs 0005 to 0009 for decisions taken after the design

## Description

Story D5 of epic M8 (see the epic for the shared rules). Design: `docs/plans/2026-12-09-technical-docs-design.md` section 2.4 (on main after D1). The four ADRs in `docs/decisions/` lock the original design only. Five later decisions are recorded only in walkthroughs, research notes and the ops log.

Write one ADR per decision in the same format as `docs/decisions/0001-dagster-oss-over-airflow.md` (read 0001 to 0004 first and match their headings and Status line). The Status date is the date the decision was taken according to the records, not today. Each ADR cites the walkthroughs, research notes or ops-log headings where it was decided.

| ADR | Decision | Records |
|---|---|---|
| 0005 | The pair-form exposure query is kept over the dissolved-buffer form | `docs/research/2026-11-23-exposure-query-plans.md`, `docs/research/2026-11-28-exposure-join-order.md`, walkthroughs 20, 45, 51 |
| 0006 | Same-id hotspot conflicts within a slice are resolved by the rule added after the 2026-12-04 failure | Walkthroughs 62 and 63, ops log |
| 0007 | PostGIS data lives on the SSD, its path read from untracked host config | `docs/research/2026-12-04-postgis-fsync-latency.md`, walkthroughs 53, 55, 58, 61 |
| 0008 | The Dagster webserver binds to the tailnet address only | Walkthrough 56, ops log |
| 0009 | The off-site copy covers raw FIRMS files and the newest dump with its counts sidecar, never deletes, and has no read credential of its own | Walkthrough 37, st-191c ops-log section |

Do not change `AGENTS.md` or `README.md` here; story D6 adds the new ADRs to both.

## Acceptance Criteria

- [ ] `docs/decisions/` contains five new files numbered 0005 to 0009 with kebab-case slugs.
- [ ] `tests/test_adrs.py` asserts every ADR file 0001 to 0009 has the same H2 heading set as 0001 and a Status line with a `YYYY-MM-DD` date, and passes.
- [ ] Each of 0005 to 0009 links at least one walkthrough, research note or ops-log heading that exists; the test asserts the links resolve.
- [ ] `docs/walkthroughs/70-adrs.md` has the four walkthrough H2 headings.
- [ ] No em dash in the new files; `scripts/scan-identity` and `scripts/scan-identity --history` print nothing; `uv run pytest -q` and the lint gate pass.
