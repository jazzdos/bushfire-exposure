---
id: st-7287
title: Technical documentation (M8)
type: epic
priority: P2
depends_on: [st-204e, st-6ad4, st-d91e, st-d96e, st-35a7, st-32a0]
touches: []
exclusive: false
created: 2026-12-09
updated: 2026-12-09
---
# Technical documentation (M8)

## Description

Milestone M8. Jarrod approved the design on 2026-12-09: `docs/plans/2026-12-09-technical-docs-design.md` (it lands on main with story D1; until then it is uncommitted at `.worktrees/feature/technical-docs/docs/plans/2026-12-09-technical-docs-design.md` under the repository root).

The repo documents plans, decisions, changes (walkthroughs) and history (`docs/ops-log.md`), but nothing describes the system as it runs now, and procedures are scattered across walkthroughs and ops-log entries. This epic adds a current-state reference (`docs/architecture.md`), eight operator runbooks (`docs/runbooks/`), drift tests that fail when code gains an undocumented command, table, unit, schedule, service, env var or Terraform resource, and then the public-reader documents (`docs/method.md`, ADRs 0005 to 0009, a README refresh, a banner on the 2026-11-20 design doc).

Readers: phase 1 (stories D1 to D3, P2) is for the operator, Jarrod and the agents that run luminosity. Phase 2 (D4 to D6, P3) is for the public reader after the visibility flip.

Shared rules for every child story:

- Facts come from the code or the ops log and are cited with a repo path, an ops-log heading link or a post-rewrite commit sha. Where code and an older doc disagree, the code wins and the walkthrough lists the disagreement. Docs record observed state with its date; they never decide what should be on.
- Documentation stories never change behaviour. Something surprising in the code is described as it is and filed as a separate story.
- Writing follows `pillars/writing.md` in the standards repo: flat factual prose, headers that name content, no em dashes.
- Names only for secrets and 1Password fields. Tracked files hold no IP (127.0.0.1 is allowed), username, home path, 12-digit number or email address. `scripts/scan-identity` and `scripts/scan-identity --history` must print nothing. `ssh luminosity` lines in docs quote the remote command.
- Each story adds `docs/walkthroughs/NN-<slug>.md` with H2 sections What changed, Why, How to check, Likely questions; numbers 66 to 71 are reserved for D1 to D6.
- Luminosity contact only in D3, inside 04:30Z to 15:00Z by the luminosity clock, never from 01:50Z to 04:30Z or 15:20Z to 16:10Z, never with a Dagster run in progress, each check once.
- Gates: `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`. Colima and `scripts/db-up` must be running on lux.

Per Jarrod's option (c) of 2026-11-20, this epic depends on its child stories and is closed with `story done --allow-empty` after the last child merges.

## Implementation Notes

- 2026-12-09T02:25:04.382Z: Filed 2026-12-09 from the approved design (docs/plans/2026-12-09-technical-docs-design.md). Per option (c) this epic depends on its six children (st-204e, st-6ad4, st-d91e, st-d96e, st-35a7, st-32a0) and is closed with story done --allow-empty after the last child merges. A child added later must be added to depends_on by hand.
