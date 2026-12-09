---
id: st-35a7
title: Record ADRs 0005 to 0009 for decisions taken after the design
type: chore
epic: st-7287
priority: P3
depends_on: [st-204e]
touches: [docs/decisions/0005-pair-form-exposure-query-over-dissolved-buffer.md, docs/decisions/0006-same-id-hotspot-conflict-rule.md, docs/decisions/0007-postgis-data-on-ssd-path-from-host-config.md, docs/decisions/0008-dagster-webserver-binds-tailnet-only.md, docs/decisions/0009-off-site-copy-scope-and-no-read-credential.md, docs/walkthroughs/31-site.md, docs/walkthroughs/33-publish-s3.md, docs/walkthroughs/65-postal-areas-geojson.md, docs/walkthroughs/70-adrs.md, src/fire_exposure/publish/queries.py, src/fire_exposure/publish/render.py, src/fire_exposure/publish/site.py, src/fire_exposure/publish/sql/postal_areas.sql, src/fire_exposure/s3.py, tests/test_adrs.py, tests/test_publish.py, tests/test_readme_links.py, tests/test_s3.py, tests/test_site_orchestration.py]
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

## Implementation Plan

# Plan for st-35a7: ADRs 0005 to 0009

Worktree: `.worktrees/st-35a7`. All pointers below were checked against the worktree on 2026-12-09. No luminosity contact. Only the new test file runs during implementation; the full suite is left to final verification (it must not run twice at once).

## Findings from verification

- `docs/decisions/` holds 0001 to 0004 only. Format: line 1 `# 000N <Title>`, blank, `Status: accepted, YYYY-MM-DD.`, then exactly three H2s: `## Context`, `## Decision`, `## Consequences`.
- Dates the records give (the Status date is the decision date, not today):
  - 0005: 2026-11-28. The project owner approved keeping the pair form and moving the mesh_block join after DISTINCT (`docs/research/2026-11-28-exposure-join-order.md`, section "Question and decision"). The dissolved form had won the 2026-11-23 comparison on 2021-02-02 (walkthrough 20, research note 2026-11-23) but lost on dense date 2026-11-17. AC4 was amended 2026-12-02; mention that in Context, not as the Status date.
  - 0006: 2026-12-07. Jarrod chose the rule on 2026-12-07 (ops-log "2026-12-07 Daily hotspots failure for partition 2026-12-04", section "Repair path and approvals"). Shipped 2026-12-07, first loaded on the 2026-12-08 tick (walkthrough 63, ops-log "2026-12-08 Hotspots conflict fix shipped and 2026-12-04 loaded").
  - 0007: 2026-12-04. Jarrod approved the move on 2026-12-04 (walkthrough 55 "Why"). Moved 2026-12-05 (ops-log "2026-12-05 PostGIS data directory moved to the root SSD"). The old directory was removed 2026-12-07 (walkthrough 61).
  - 0008: 2026-11-22. Jarrod set the tailnet address at step H2 (ops-log "2026-11-22 First deploy to luminosity"); he confirmed on 2026-12-04 that it stays (walkthrough 56).
  - 0009: 2026-12-08. Scope and no-delete behaviour were taken in st-6e43 (ops-log "2026-12-08 Off-site sync added, not yet shipped", walkthrough 37). The restore read path was decided by Jarrod on 2026-12-09 (option A: the existing operator AWS profile on lux, one-off, no new key, no policy change). It is recorded only on the board in story st-191c.
- st-191c is parked: it has no ops-log section or walkthrough on main. ADR 0009 must not link either. It may state the option A decision in prose, naming story st-191c and the date 2026-12-09, with no markdown link (the story file may move when the story closes).
- Reserved: `docs/runbooks/` and `docs/method.md` do not exist on main. Do not link them.
- Code and older doc disagreements to record in walkthrough 70 (code or later record wins):
  1. `docs/research/2026-11-23-exposure-query-plans.md` and walkthrough 20 say the dissolved form won and st-845d would switch to it. It was rejected on 2026-11-28 (the note's own header says superseded).
  2. The design doc section 4 had a LAN bind and `/mnt/data/fire-exposure/pg` as the PostGIS volume; both were replaced (walkthroughs 56, 55, 58).
  3. Design section 7 describes the off-site copy as "newest dump and new raw NRT files"; code (`src/fire_exposure/offsite.py`) copies every `firms_*` raw file (NRT and SP), the newest dump and its `.counts` sidecar.
- **Out-of-touches change required.** `tests/test_readme_links.py::test_links_to_all_four_adrs` globs `docs/decisions/0*.md` and asserts `len(adrs) == 4`, so adding five ADRs fails the full gate. README.md and AGENTS.md must not change here (story D6 does it). Minimal fix: restrict that test's glob to `000[1-4]-*.md` (keep `len == 4` and the README mention check) with a one-line comment that D6 widens it. Report this to the orchestrator as a deviation from the `touches` list.

## Steps

1. Batch 1, task `t1-tests` (red first): create `tests/test_adrs.py` (no database; no import from other test modules) and edit `tests/test_readme_links.py` as above. Run `uv run pytest -q tests/test_adrs.py tests/test_readme_links.py`. Expected: the new test fails on the missing ADR files and walkthrough, and `test_readme_links.py` passes.
   The tests prove:
   - `test_adr_files_0001_to_0009_exist`: for each n in 1..9 exactly one file `docs/decisions/000n-*.md`, kebab-case stem `^000\d-[a-z0-9]+(-[a-z0-9]+)*$`.
   - `test_adr_h2_set_matches_0001`: the H2 heading set of each ADR equals that of 0001 (read from 0001 at runtime; also assert it is `{Context, Decision, Consequences}` so a corrupt 0001 cannot weaken the check).
   - `test_adr_title_and_status_line`: line 1 is `# 000n <non-empty title>` with n equal to the file number; the file has a line matching `^Status: (accepted|superseded[^,]*), (\d{4}-\d{2}-\d{2})\.$` and the date parses with `datetime.date.fromisoformat` and is not after today.
   - `test_new_adrs_link_existing_records`: for 0005 to 0009, collect markdown links `[text](target)` with relative targets; resolve each against the ADR's directory (strip the `#fragment`); assert every file exists; when the target is `ops-log.md` assert the fragment is in the set of GitHub slugs of the `##` and `###` headings of `docs/ops-log.md` (slug = lowercase, drop chars not `\w`, whitespace or hyphen, spaces to hyphens; reimplement locally); assert each of 0005 to 0009 has at least one link whose resolved path is under `docs/walkthroughs/`, `docs/research/` or is `docs/ops-log.md`. Failure messages name the ADR and the link.
   - `test_adr_0009_does_not_link_st_191c_records`: ADR 0009 has no link whose target contains `st-191c`, and does not link an ops-log fragment containing `191c` (keeps it off unmerged records).
   - `test_adrs_and_walkthrough_have_no_em_dash`: no `"\N{EM DASH}"` in 0001 to 0009 or walkthrough 70 (use the escape, not the literal character, in the test source).
   - `test_adrs_are_identity_safe`: for 0005 to 0009 and walkthrough 70: no 12-digit number, no IPv4 other than `127.0.0.1`, no email-like string, no `/Users/` or `/home/` path.
   - `test_walkthrough_70_headings`: `docs/walkthroughs/70-adrs.md` starts with `# 70 `, and its H2 list equals `["What changed", "Why", "How to check", "Likely questions"]` in order.
   - `test_walkthrough_70_names_every_new_adr`: the walkthrough text names each of the five ADR file names.
2. Batch 2, three independent tasks writing different files (the test now turns green):
   - `t2-adrs-0005-0006`: `docs/decisions/0005-pair-form-exposure-query-over-dissolved-buffer.md` and `docs/decisions/0006-same-id-hotspot-conflict-rule.md`.
   - `t3-adrs-0007-0009`: `docs/decisions/0007-postgis-data-on-ssd-path-from-host-config.md`, `docs/decisions/0008-dagster-webserver-binds-tailnet-only.md`, `docs/decisions/0009-off-site-copy-scope-and-no-read-credential.md`.
   - `t4-walkthrough`: `docs/walkthroughs/70-adrs.md`.
3. Final check in the last task of batch 2 order (run by whichever finishes last, or by final verification): `uv run pytest -q tests/test_adrs.py tests/test_readme_links.py`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity`, `scripts/scan-identity --history` (both print nothing), and `grep -n $'\xe2\x80\x94' docs/decisions/000[5-9]-*.md docs/walkthroughs/70-adrs.md` prints nothing. The full `uv run pytest -q` is left to final verification.

## What each artifact proves

- `tests/test_adrs.py` pins the format (same H2 set as 0001, dated Status line), that each new ADR cites a record that exists on main, and that the walkthrough has its four headings.
- The edit to `tests/test_readme_links.py` keeps the README gate meaning "README mentions ADRs 0001 to 0004" until D6 extends it.

## Implementation Notes

- 2026-12-09T14:31:55.527Z: Lease heartbeat: st-35a7 work running in the orchestrator session.
- 2026-12-09T15:11:56.164Z: Lease heartbeat: st-35a7 work running in the orchestrator session.
- 2026-12-09T15:51:56.885Z: Lease heartbeat: st-35a7 work running in the orchestrator session.
- 2026-12-09T16:31:57.879Z: Lease heartbeat: st-35a7 work running in the orchestrator session.
- 2026-12-09T17:11:58.401Z: Lease heartbeat: st-35a7 work running in the orchestrator session.
