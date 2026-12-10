---
id: st-32a0
title: Refresh the README and mark the 2026-11-20 design as the original plan
type: chore
epic: st-7287
priority: P3
depends_on: [st-6ad4, st-d96e, st-35a7]
touches: [AGENTS.md, README.md, docs/plans/2026-11-20-bushfire-exposure-design.md, docs/walkthroughs/71-readme-refresh.md, tests/test_readme_links.py]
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
- 2026-12-10T07:20:57.239Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T08:00:57.927Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T08:40:58.633Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T09:20:59.375Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T10:01:01.536Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T10:41:03.054Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T11:21:03.964Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T12:01:04.830Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T12:07:53.265Z: Committed 9493909 on story/st-32a0. Build verification: 1736 passed, 1 skipped, 3 deselected; ruff, format and mypy clean. Design-doc diff is two added lines under the H1. Filed the AGENTS.md 'design doc is the spec' line as a separate story.
- 2026-12-10T12:41:05.692Z: Lease heartbeat: st-32a0 work running in the orchestrator session.
- 2026-12-10T13:21:06.445Z: Lease heartbeat: st-32a0 work running in the orchestrator session.

## Implementation Plan

## Findings from exploration (worktree st-32a0, main at 662ed6b)

- Prerequisites are on main: `docs/architecture.md`, `docs/runbooks/` (8 files), `docs/method.md`, `docs/decisions/0001` to `0009`, `docs/ops-log.md`, walkthroughs 66, 67, 69, 70. Walkthrough 71 does not exist yet (72 does).
- `README.md` stale lines: (a) Limits bullet says "NASA's notice says Terra MODIS observations cease on 2026-12-01 (Aqua continues)", but `src/fire_exposure/areas.toml` sets `until` only for VIIRS_SNPP (2026-11-02) and none for MODIS (finding for walkthrough 69 item 5; the code wins). (b) The Query plan paragraph calls st-970e "the subject of follow-up st-970e"; st-970e is done (walkthrough 54, `docs/research/2026-12-04-abs-exposed-sort-spill.md`). (c) The Run it locally closing paragraph points the schedule, deployment and backups at `docs/decisions/0001...` and the design doc; it should point at `docs/architecture.md` and `docs/runbooks/`. (d) Decisions lists only ADRs 0001 to 0004 and calls the design doc "the spec".
- `tests/test_readme_links.py`: `REQUIRED_H2` pins eight headings with an order check that tolerates extra headings between them (iterator trick); `test_links_to_all_four_adrs` was narrowed by D5 to `000[1-4]-*.md`; `test_every_relative_link_resolves_to_a_tracked_file` compares each link path to `git ls-files`, so a directory link such as `docs/runbooks/` would fail unless the test accepts a directory that holds tracked files.
- Other readers: `tests/test_deploy_config.py` reads the design doc with substring and `not in` checks only (lines 1025, 1159, plus an em dash scan at 1052), so an added banner is safe provided it has no em dash, no "LAN bind address", no "luminosity's LAN address" and no `Volume at /mnt/data/fire-exposure/pg`. `tests/test_architecture_doc.py::test_agents_md_has_no_stale_status_and_links_the_architecture_doc` and `tests/test_runbooks.py::test_doc_links_every_runbook` read `AGENTS.md`; adding ADR lines and a Purpose pointer does not break them (do not remove existing runbook links or add the stale strings "M0 (in progress)", "not present until that merges", "Once S01 lands").
- Design doc head: line 1 H1, line 2 blank, line 3 `Status: approved ...`. Inserting `""` plus a banner line after line 1 gives a diff of added lines only, directly under the H1.
- Finding for a separate story (not fixed here): the README says the 2026-11-20 design is "the spec"; AGENTS.md Purpose says the same. After this story the design is the original plan and `docs/architecture.md` is the current state. AGENTS.md's Board conventions line "The design doc is the spec" is outside this story's edit scope and is left alone, and the walkthrough lists it.

## Plan

1. `tests/test_readme_links.py` (tests first, they fail until steps 2 to 4 land):
   - Update `REQUIRED_H2` to: What and why, Data sources and licences, Architecture, Exposure method and limits, Run it locally, Query plan, Map, Operations, Decisions (Operations immediately before Decisions; the existing order test proves the sequence).
   - Make the link test accept a link to a directory that contains tracked files (compute `tracked_dirs` from the parents of `git ls-files` entries; a path passes if it is in `tracked` or `tracked_dirs`). Keep all other assertions.
   - Replace `test_links_to_all_four_adrs` with `test_links_to_every_adr`: glob `[0-9][0-9][0-9][0-9]-*.md` in `docs/decisions`, require at least 9 (and exactly the numbers 0001 to 0009 present), and require each file name to appear in the README text.
   - New `test_operations_section_links_architecture_runbooks_and_ops_log`: `_section(text, "Operations")` contains the relative link targets `docs/architecture.md`, `docs/runbooks/` and `docs/ops-log.md` (assert via `_link_targets` on the section text, using the raw target strings), and the Operations heading index is directly before Decisions in `_h2_headings`.
   - New `test_exposure_method_section_links_method_doc`: the "Exposure method and limits" section links `docs/method.md`.
   - New `test_readme_no_longer_calls_st_970e_a_follow_up`: "follow-up st-970e" and "follow-up" adjacent to "st-970e" absent; if `st-970e` appears it appears with `docs/walkthroughs/54-abs-exposed-sort-spill.md` linked. Also assert the Terra-ceasing claim is gone: "Terra MODIS observations cease" not in README.
   - New `test_design_doc_banner`: read `docs/plans/2026-11-20-bushfire-exposure-design.md`; line 0 is the H1 `# Bushfire exposure monitor: design`; the first non-blank line after it starts with `>` and contains `original plan of 2026-11-20` and a link whose target is `architecture.md` resolved relative to `docs/plans/` (i.e. `../architecture.md`) to the tracked file `docs/architecture.md`; the banner is within the first 4 lines; the line `Status: approved section by section on 2026-11-20` still follows it; no em dash.
   - New `test_agents_md_lists_adrs_5_to_9_and_points_purpose_at_architecture`: under `## Locked decisions` there are bullets for `ADR 0005` to `ADR 0009` (and still 0001 to 0004); the `## Purpose` section contains `docs/architecture.md`.
   - New `test_readme_refresh_walkthrough_has_the_four_headings`: `docs/walkthroughs/71-readme-refresh.md` exists, its H2 headings equal What changed, Why, How to check, Likely questions in order, and it has no em dash, no `/Users/`, no IPv4 other than 127.0.0.1, no 12-digit number and no email-like string. (This test reads a file written by the walkthrough task; it fails until that task lands.)
2. `README.md`:
   - In "Exposure method and limits" add a sentence after the first paragraph: the full method is in `docs/method.md` (link `docs/method.md`).
   - Rewrite the sensor-mix bullet to follow the code: VIIRS S-NPP delivery stopped on 2026-11-02 and `src/fire_exposure/areas.toml` requests it until that date; VIIRS NOAA-20, NOAA-21 and MODIS have no date limit in the area config; NOAA-21 SP data starts on 2023-03-01; counts across the 2020-21 season and current days are not like for like. Drop the Terra MODIS cessation claim. Keep "geolocation error" present elsewhere.
   - In "Run it locally" replace the last sentence of the paragraph before the gates block: the daily schedule, deployment and backups are described in `docs/architecture.md`, the procedures are in `docs/runbooks/`, and none is needed to run locally. Keep the `scripts/db-up`, `fire-exposure demo`, "no network access" and "no FIRMS key" text unchanged.
   - In "Query plan" replace "which is the subject of follow-up st-970e" with a past-tense sentence: st-970e removed the spill by moving the dwellings numbers into a materialized CTE (walkthrough `docs/walkthroughs/54-abs-exposed-sort-spill.md`, note `docs/research/2026-12-04-abs-exposed-sort-spill.md`). Do not state timings beyond what walkthrough 54 records (median 4077.3 ms against 5455.0 ms on 2026-11-17 on luminosity, 2026-12-04).
   - Add `## Operations` before `## Decisions`: a few flat sentences linking `docs/architecture.md` (what runs now), `docs/runbooks/` (procedures for shipping, rollback, restores, failed partitions, key rotation and alerts) and `docs/ops-log.md` (dated record of what was done on the deployment).
   - In Decisions list ADRs 0001 to 0009 with their titles and links (file names: 0005-pair-form-exposure-query-over-dissolved-buffer, 0006-same-id-hotspot-conflict-rule, 0007-postgis-data-on-ssd-path-from-host-config, 0008-dagster-webserver-binds-tailnet-only, 0009-off-site-copy-scope-and-no-read-credential). Change the closing sentence to: the original plan is the 2026-11-20 design doc, the current state is `docs/architecture.md`.
   - No em dashes, no home paths, no IPs except 127.0.0.1. Screenshot and run commands untouched.
3. `docs/plans/2026-11-20-bushfire-exposure-design.md`: insert, directly after line 1, a blank line and `> This is the original plan of 2026-11-20. The current state of the repo is in [docs/architecture.md](../architecture.md).` (no em dash). Change nothing else. Verify with `git diff main -- docs/plans/2026-11-20-bushfire-exposure-design.md` showing only `+` lines.
4. `AGENTS.md`: in Purpose, after the spec sentence add: the current state is in `docs/architecture.md` (the design doc is the original plan). Under Locked decisions add bullets for ADR 0005 to ADR 0009 in the same short style, using the ADR titles. Leave Current state, Runbooks and every other section as is.
5. `docs/walkthroughs/71-readme-refresh.md` with exactly the H2 headings What changed, Why, How to check, Likely questions. What changed lists the four edits and the test changes (including the directory-link allowance and the widened ADR test). It includes a "Where the records disagree with the code" list: (1) README Terra MODIS cessation versus `src/fire_exposure/areas.toml` (no MODIS limit), the README now follows the code, resolving walkthrough 69 item 5; (2) README st-970e called a follow-up versus walkthrough 54; (3) AGENTS.md Board conventions still says "The design doc is the spec", left alone as outside this story's files, a finding for a separate story; (4) README Run it locally pointed at ADR 0001 for the schedule and deployment. States no change to `src/`, `deploy/`, `infra/`, migrations, and no luminosity contact. How to check gives `uv run pytest -q tests/test_readme_links.py tests/test_deploy_config.py -k "readme or design or walkthrough"` is not needed; give the real commands: `uv run pytest -q tests/test_readme_links.py tests/test_architecture_doc.py tests/test_runbooks.py tests/test_adrs.py tests/test_method_doc.py`, `git diff main -- docs/plans/2026-11-20-bushfire-exposure-design.md`, the identity scans, and the two gates. Likely questions: why the original-plan banner; why the design doc is otherwise unchanged; why `docs/runbooks/` is a directory link; why ADR test widened; why Terra MODIS was dropped.
6. Final verification (orchestrator, once): `scripts/scan-identity`, `scripts/scan-identity --history`, `uv run pytest -q` (db-marked tests need Colima and `scripts/db-up`; the full suite takes hours), `uv run ruff check && uv run ruff format --check && uv run mypy`. Per-task checks run only `uv run pytest -q tests/test_readme_links.py tests/test_architecture_doc.py tests/test_runbooks.py tests/test_adrs.py tests/test_method_doc.py` and `tests/test_deploy_config.py -k design` plus the identity scan.

## What each test proves

- Heading-order test: Operations exists and sits before Decisions, existing eight headings keep their order.
- Link test: every README relative link, including the new directory link, resolves to tracked content.
- ADR test: every ADR file in `docs/decisions/` (0001 to 0009) is linked from the README.
- Operations and method tests: the three Operations links and the `docs/method.md` link are present in the right sections.
- Stale-line test: st-970e is no longer a follow-up and the Terra claim is gone.
- Banner test: banner text and link sit directly under the H1 and the original Status line follows.
- AGENTS test: ADRs 0005 to 0009 under Locked decisions and the Purpose pointer.
- Walkthrough test: four H2 headings and identity-safe text.
