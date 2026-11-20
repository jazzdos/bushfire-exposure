---
id: st-6c8f
title: Foundation (M0)
type: epic
priority: P0
depends_on: [st-18e2, st-3b45, st-3b60, st-a950, st-c012]
touches: []
exclusive: false
created: 2026-11-20
updated: 2026-11-20
parked_complexity: routine
---
## Description

Milestone M0 of the v1 design (`docs/plans/2026-11-20-bushfire-exposure-design.md`, sections 8, 9 and 13): a local PostGIS for tests, the project triad and ADRs, CI, the migration runner and the standards-repo registration. The uv skeleton (Python 3.12, pytest, ruff, mypy strict) is already on main.

Board conventions, for every story:

- Story text names other board entries by their planning ref (epics E0 to E7, stories S01 to S37, some lettered such as S13a) and human steps by H1 to H7. `docs/plans/2026-11-20-story-refs.md` maps each ref to its story id.
- The design doc is the spec; read the sections a story names.
- Each story adds a walkthrough note `docs/walkthroughs/NN-<slug>.md` (NN is the board ref number) with the H2 sections What changed, Why, How to check, Likely questions. Jarrod is walked through each story before he merges it.
- Once S01 lands, the test gate runs `db`-marked tests: Colima must be running and `scripts/db-up` must have been run before `story done`.
- Migrations go in `src/fire_exposure/sql/migrations/` and are numbered by story so parallel stories never collide: story NN uses `NN01_<slug>.sql`, `NN02_<slug>.sql` and so on (S08 writes `0801_landing.sql`; S04's base migration is `0001_base.sql`). Never edit an applied migration.
- Each CLI command lives in its own module `src/fire_exposure/cli/<command>.py` exposing `register(app)`; `cli/__init__.py` (S04) discovers the modules, so a story adding a command touches only its own module.
- Copy patterns or small functions from sibling repos with a provenance comment (`# Adapted from <repo>/<path> at <short sha>`); never import from them. Never modify `~/Documents/ZZ. Archive/Bushfire` or `~/Documents/env-health`.
- Tracked files never contain a personal email, a LAN or tailnet IP, an absolute home path or an ssh username. `scripts/scan-identity` (S02) runs the STANDARDS section 5 scan and drops only the exact matches `127.0.0.1` and `0.0.0.0`, which the test database and container binds need. The FIRMS MAP_KEY never appears in logs, files or commit text.
- Changes to `~/Documents/standards` are never committed by a worker: the story writes a `git format-patch` file to `docs/handoffs/` and Jarrod applies it at merge (H5). Every STANDARDS.md change carries a CHANGELOG.md line (STANDARDS line 3).
- Downloads over 500 MB run on luminosity after a byte estimate. Never interrupt jobs on susanna.

Human steps (not stories; a story that needs one that is not done is parked with `story park`):

- H1: create the private GitHub repo `jazzdos/bushfire-exposure` and push main.
- H2: FIRMS MAP_KEY (registration uses Jarrod's email) and 1Password items in the `luminosity` vault: FIRMS MAP_KEY, PostGIS password, Discord webhook, Kuma push URL, web bind address.
- H3: create the Uptime Kuma push monitor (the host holds no Kuma admin login).
- H4: `terraform plan` and `terraform apply` for `infra/` with AWS credentials from the `Dev` vault, then store the site uploader and backup uploader access keys as `luminosity` vault items (S33 and S37 reference them).
- H5: merge each story after its walkthrough (merge mode local), and apply any standards-repo patch the story left in `docs/handoffs/` (`git -C ~/Documents/standards am <patch>`).
- H6: flip the repo to public.
- H7: on luminosity, create `/mnt/data/fire-exposure` with `pg`, `raw` and `curated` subdirectories, owned by the luminosity login user and its primary group, mode 755 (needs root; the accu-tracker precedent used a root container with Jarrod's approval). Needed before S24b.

## Implementation Plan

Epic closure, no code. Per Jarrod's answer of 2026-11-20 (option c), this epic closes with `story done --allow-empty` once every child is done; the planner and build-flow steps do not apply because the epic has no work of its own.

Closure check, run by the orchestrator from the main checkout:

1. Every child of the epic (`story list` filtered on epic st-6c8f) appears in `depends_on`, and each one is done: st-c012, st-a950, st-18e2, st-3b45, st-3b60.
2. Each child's merge commit is on main: st-c012 71ba172, st-a950 46bb37b, st-18e2 d38ca64, st-3b45 81d2f39, st-3b60 999e6d4.
3. The M0 outcomes in the Description exist on main: local PostGIS test database (st-c012), root triad and ADRs (st-a950), CI workflow (st-18e2), migration runner and base schemas (st-3b45), and the standards codename registration, applied in the standards repo as b321cc6 (st-3b60).
4. `story done st-6c8f --allow-empty` runs the command gates on the worktree cut from main.

## Implementation Notes

- 2026-11-20T07:22:26.465Z: Answer 2026-11-20: Jarrod approved option (c). This epic now depends on its child stories (st-18e2,st-3b45,st-3b60,st-a950,st-c012), so it becomes ready only when every child is done; the worker then closes it with story done --allow-empty. A child added to this epic later must be added to its depends_on by hand.
- 2026-11-20T09:41:12.054Z: Closed 2026-11-20 per Jarrod's option (c): all five children are done and merged on main (st-c012 71ba172, st-a950 46bb37b, st-18e2 d38ca64, st-3b45 81d2f39, st-3b60 999e6d4); the standards codename patch is applied as b321cc6. Main at ef37255 passes 248 tests, ruff, format, mypy and actionlint. No code change, so story done uses --allow-empty.

## Questions

- 2026-11-20T05:24:49.647Z: Epic st-6c8f (Foundation (M0)) has no work of its own and no acceptance criteria; it is complete only when its 5 child stories are done (in-review: st-3b60, st-a950; blocked: st-c012; todo: st-18e2, st-3b45). The loop offers it as a ready story, so it is parked rather than closed with an empty commit, which would mark the milestone done early. Options: (a) you mark it done yourself once every child is done; (b) a worker closes it with `story done --allow-empty` after the last child merges; (c) something else. Which one?
