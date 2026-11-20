---
id: st-ff7c
title: Hand off the fire-exposure remote for the standards inventory
type: chore
priority: P3
depends_on: []
touches: [docs/handoffs/2026-11-standards-remote.patch]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---

## Description

On 2026-11-20 the repo was pushed to a new private GitHub repo, github:jazzdos/bushfire-exposure. The fire-exposure row in inventory/projects.md of the standards repo still has 'none yet' in its Remote column. Workers never commit to ~/Documents/standards (board convention H5), so this story writes a git format-patch made in a throwaway clone of the standards repo to docs/handoffs/, the same way st-3b60 did, and Jarrod applies it. The patch changes only that cell and adds a CHANGELOG.md entry if the standards repo's convention requires one.

## Acceptance Criteria

- [ ] docs/handoffs/ holds a git format-patch file whose diff changes the fire-exposure Remote cell in inventory/projects.md from 'none yet' to github:jazzdos/bushfire-exposure
- [ ] git apply --check of the patch succeeds against a fresh clone of the standards repo at origin/main
- [ ] scripts/scan-identity exits 0

## Implementation Plan

# st-ff7c plan: standards patch recording the fire-exposure remote

## Verified against reality (worktree `.worktrees/st-ff7c`, cut from main at 0bccf23)
- `docs/handoffs/` exists and holds only `2026-11-standards-codename.patch` (st-3b60). The new patch goes beside it. `scripts/scan-identity`, `scripts/scan-history` and `scripts/db-up` exist. The worktree's `origin` is `https://github.com/jazzdos/bushfire-exposure.git`.
- `~/Documents/standards`: `main` and `origin/main` are both b321cc6, which already contains the st-3b60 change. `inventory/projects.md` line 1 is `updated: 2026-11-20`, so it needs no edit. Line 40 is the `fire-exposure` row, and its Remote cell (sixth column) is `none yet`. The `margarine` row on line 39 also contains `none yet` twice, so the edit must be anchored to the row that starts with `| fire-exposure |`.
- `CHANGELOG.md` is newest first: `# Changelog`, a blank line, then entries of `## <date> <title>`, a blank line, one `- ` bullet, a blank line. The top entry is `## 2026-11-20 fire-exposure codename registered`. The new entry goes above it. STANDARDS section 12 does not require a CHANGELOG line for inventory-only changes, but the `rl-tba archived in place` entry is precedent for one, so the story's instruction to add one is followed.
- `scripts/check.sh` in the standards clone runs markdownlint (via `bunx --bun`), a relative-link check, the skill-policy tests and `tests/*/run.sh`. It runs against the clone, never against `~/Documents/standards`.
- The precedent patch was produced with `git format-patch -1 --no-signature --stdout`, author `jazzdos <33918812+jazzdos@users.noreply.github.com>`, date `Fri, 20 Nov 2026 12:00:00 +0800`, and ends with the two attribution trailers. This patch reuses that shape.
- Known residual, not fixed here because the story limits the patch to the Remote cell: the row's Notes cell still says "Remote not yet created." after the patch applies. The implementer reports it in the final message so Jarrod can decide on a follow-up. The patch must not change it.
- Known residual 2: the story says the patch adds a CHANGELOG entry, which will also not mention the Notes text. That is fine.

## Steps (one task, one batch)
1. Record `git -C ~/Documents/standards status --porcelain > $SCRATCH/st-ff7c.standards-before.txt`.
2. `T=$(mktemp -d "$SCRATCH/st-ff7c-clone.XXXXXX")`, `git clone ~/Documents/standards "$T/standards"`, then `git -C "$T/standards" switch -c st-ff7c-remote b321cc6` so the base is exactly origin/main.
3. In the clone, edit `inventory/projects.md` (only the fire-exposure row, Remote cell: `none yet` to `github:jazzdos/bushfire-exposure`) and insert the new CHANGELOG entry `## 2026-11-20 fire-exposure remote recorded` with one bullet above the existing top entry.
4. Commit in the clone with `-c user.name=jazzdos -c user.email=33918812+jazzdos@users.noreply.github.com -c commit.gpgsign=false`, `--date`, and `GIT_COMMITTER_DATE`, both `2026-11-20T12:00:00+08:00`. Subject `docs: record fire-exposure remote`. The body is free of home paths, scratch paths, personal emails, IPs and ssh usernames, and ends with the two trailers.
5. `git -C "$T/standards" format-patch -1 --no-signature --stdout > docs/handoffs/2026-11-standards-remote.patch` in the worktree.
6. Verify the patch content, apply in a second fresh clone at b321cc6, run `scripts/check.sh` in the clone with the patch applied, confirm `~/Documents/standards` status is unchanged, run `scripts/scan-identity` and `scripts/scan-history` in the worktree with the patch staged, then run the project gates.
7. Clean up the temp clones. Do not run `git commit` in the worktree.

## What each check proves
- `git apply --numstat` listing exactly `CHANGELOG.md` and `inventory/projects.md`, and exactly one `-`/`+` pair in `inventory/projects.md` (apart from context), proves the patch is scoped as the story requires.
- `git apply --check` in a second fresh clone at b321cc6 proves the patch applies to origin/main (acceptance criterion 2).
- `scripts/check.sh` in the clone with the patch applied proves the CHANGELOG entry passes markdownlint and the link check.
- `scripts/scan-identity` exit 0 with the patch staged (acceptance criterion 3) proves the tracked patch file contains no home path, IP or non-allowlisted email. `scan-history` proves the same for history.
- An unchanged `git -C ~/Documents/standards status --porcelain` proves the standards working tree was never touched (board convention H5).
- `uv run pytest -q` and the ruff/mypy gate staying green prove this docs-only change left the code alone.

## Orchestrator amendment

The same row edit also deletes the Notes-cell sentence `Remote not yet created.`, since leaving it would contradict the new Remote cell; the row is still one changed line, and the CHANGELOG bullet says so. This replaces the residual noted above.

## Implementation Notes

- 2026-11-20T09:26:05.121Z: Built 2026-11-20 with kit:build-flow (one task, reviewed clean). Commit on story/st-ff7c adds docs/handoffs/2026-11-standards-remote.patch. Evidence: git apply --check exits 0 on a fresh clone of the standards repo at origin/main b321cc6 (re-run by the orchestrator); the applied row has Remote github:jazzdos/bushfire-exposure; standards scripts/check.sh exits 0 with the patch applied; ~/Documents/standards status unchanged; scan-identity and scan-history exit 0; uv run pytest -q 222 passed. Orchestrator amendment to the plan: the same row edit also drops the Notes sentence 'Remote not yet created.', which would otherwise contradict the new Remote cell. To apply: git -C ~/Documents/standards am docs/handoffs/2026-11-standards-remote.patch.

## Questions
