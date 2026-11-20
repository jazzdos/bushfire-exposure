---
id: st-3b60
title: Prepare the standards patch registering the fire-exposure codename
type: chore
epic: st-6c8f
priority: P2
depends_on: []
touches: [docs/handoffs/2026-11-standards-codename.patch, docs/walkthroughs/05-codename.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

STANDARDS section 4: a new codename needs a registry row and a matching `inventory/projects.md` row in the same commit (section 11). `bushfire` belongs to sw-wa-bushfire-pipeline; this project is `fire-exposure`. Edit `~/Documents/standards` on lux, the only device where it is edited.

- Registry row: `fire-exposure` | bushfire-exposure, daily count of WA buildings exposed to active fire by postcode from NASA FIRMS, OSM buildings and ABS 2021 data in PostGIS with Dagster | lux.
- `inventory/projects.md` row in the existing column format; notes: repo `~/Documents/bushfire-exposure`, remote not yet created, data root `~/data/fire-exposure` on lux, `/mnt/data/fire-exposure` on luminosity from M4. Set line 1 to `updated: <today>`.
- Add a CHANGELOG.md line for the STANDARDS.md change (STANDARDS line 3).
- Do not commit in the standards repo. Make the three edits on a scratch branch in a temporary clone (`git clone ~/Documents/standards`), commit there with subject `docs: register fire-exposure codename`, and write `git format-patch -1` to `docs/handoffs/2026-11-standards-codename.patch` in this repo. Jarrod applies it at merge (H5). Never touch the working tree of `~/Documents/standards`.

## Acceptance Criteria

- [ ] `git apply --check` of the patch against a fresh clone of `~/Documents/standards` exits 0, and `git apply --numstat` lists exactly `CHANGELOG.md`, `STANDARDS.md` and `inventory/projects.md`.
- [ ] The patch adds a line containing `` `fire-exposure` `` to STANDARDS.md and sets line 1 of `inventory/projects.md` to `updated: ` followed by the patch date.
- [ ] The STANDARDS section 5 scan pattern finds no match on the patch's added lines.
- [ ] `git -C ~/Documents/standards status --porcelain` is the same before and after the story.
- [ ] `docs/walkthroughs/05-codename.md` exists with the four walkthrough headings.

## Implementation Plan

# st-3b60 plan: standards patch registering `fire-exposure`

## Verified against reality (worktree `~/Documents/bushfire-exposure/.worktrees/st-3b60`)
- The worktree has no `docs/handoffs/`, no `docs/walkthroughs/` and no `scripts/`. `docs/plans/` holds the design doc and story refs. st-a950 has not merged, so `docs/walkthroughs/README.md` is absent. This story must not create it, and must not add `.gitkeep` files either, because st-a950 owns those. `docs/handoffs/` and `docs/walkthroughs/` only need to exist as parents of the two new files.
- `~/Documents/standards` is on `main` at 39553eb. Its dirty files are all under `stories/`, and the before-state is saved at `$SCRATCH/st-3b60.standards-status-before.txt` (5 lines).
- STANDARDS section 4 registry is a 3-column table (`| Codename | Project | Primary device |`). The last row is `margarine`, and the new row goes after it, in registry order. The cell format is `` `codename` `` in backticks, then project text, then device.
- `inventory/projects.md` has 9 columns: Codename | Profile | Status | Device(s) | Repo path | Remote | Data path | Last handoff | Notes. The codename cell is unbackticked. The last row is `margarine`, and the new row goes after it. Unknown cells are `?`, and "none yet" is the existing idiom for a missing remote. Line 1 is currently `updated: 2026-11-19` and becomes `updated: 2026-11-20`.
- CHANGELOG.md is newest first. After `# Changelog` and a blank line, each entry is `## <date> <title>`, a blank line, then one `- ` bullet paragraph, then a blank line.
- STANDARDS section 5 scan (read it from the clone for the exact text): `git ls-files ... | xargs -0 grep -HnoE '<regex>' | grep -vE '<allowlist>'`. It allowlists `users.noreply.github.com`, `noreply@anthropic.com`, bare `/Users/` and the `/Users/<name>` placeholder. The regex text lives only in section 5, far from the registry rows, so context lines should be clean. The check on the whole patch file confirms that.
- No contradiction between the story and the standards format. Two small deviations are noted in the walkthrough:
  - The story says "existing column format" and gives no per-column values, so the plan fills them as follows: profile `research-code` (from the design doc), status `active`, device `lux` (luminosity is listed in notes only, "from M4"), remote `none yet`, last handoff `?`.
  - STANDARDS.md line 3 (the "version v2, dated 2026-08-22" statement) is not edited. Section 4 changes get a CHANGELOG line only.

## Steps
1. Record the before-state: `git -C ~/Documents/standards status --porcelain > $SCRATCH/st-3b60.before-now.txt`, then `diff` it against the saved before-file (they must match).
2. `T=$(mktemp -d "$SCRATCH/st-3b60-clone.XXXXXX")` where `SCRATCH` is the session scratchpad directory. Then `git clone ~/Documents/standards "$T/standards"` and `git -C "$T/standards" switch -c scratch/register-fire-exposure`. The clone is a committed-state copy, so the dirty `stories/` files do not appear in it.
3. In the clone, make three edits with the Edit tool. Use the exact text given in the task prompt below.
   - `STANDARDS.md`: add the registry row after the `margarine` row.
   - `inventory/projects.md`: change line 1 to `updated: 2026-11-20` and append the new row after the `margarine` row.
   - `CHANGELOG.md`: insert the new entry as the first entry, directly under `# Changelog`.
4. Commit in the clone with explicit identity and no signing: `git -c user.name=jazzdos -c user.email=33918812+jazzdos@users.noreply.github.com -c commit.gpgsign=false commit -a`. The subject is `docs: register fire-exposure codename`. The body says why (STANDARDS section 4 needs a registry row and an inventory row in one commit, per section 11). It ends with the two attribution trailer lines. Confirm `git diff --stat HEAD~1` lists exactly 3 files.
5. Generate the patch: `mkdir -p <worktree>/docs/handoffs` and `git format-patch -1 --no-signature --stdout > <worktree>/docs/handoffs/2026-11-standards-codename.patch`. `--no-signature` drops the version footer.
6. Whole-file scan. Copy the section 5 regex and allowlist verbatim from the clone's STANDARDS.md. Run the `grep -HnoE` and `grep -vE` pair against the patch file, over ALL lines including headers and context. It must print nothing. If it prints anything, regenerate with `-U2`, then `-U1`, then `-U0`, until clean. Use `-U0` only as a last resort and re-verify `git apply --check` after each regeneration.
7. Acceptance checks, each against a FRESH clone (`git clone ~/Documents/standards "$T/fresh"`, never the edited clone):
   - `git -C "$T/fresh" apply --check <patch>` exits 0. This proves the patch applies cleanly to current standards main.
   - `git -C "$T/fresh" apply --numstat <patch> | awk '{print $3}' | sort` equals exactly `CHANGELOG.md`, `STANDARDS.md`, `inventory/projects.md`. This proves nothing else is touched.
   - `grep -c '^+| `fire-exposure` |' <patch>` is 1. This proves the registry line.
   - `grep -c '^+updated: 2026-11-20$' <patch>` is 1, and `grep -c '^-updated: 2026-11-19$' <patch>` is 1. This proves line 1 of the inventory file.
   - Apply to the fresh clone, then run `git -C "$T/fresh" apply <patch>` and check `head -1 inventory/projects.md` is `updated: 2026-11-20`.
   - Added-lines-only scan: `grep '^+' <patch> | grep -v '^+++'` through the section 5 pattern is empty. This is covered by step 6 but is asserted explicitly.
   - `git -C ~/Documents/standards status --porcelain | diff - <saved-before-file>` is empty. This proves the working tree was never touched.
8. Write `docs/walkthroughs/05-codename.md`: H1, then exactly the four H2 sections `## What changed`, `## Why`, `## How to check`, `## Likely questions`, in that order. It uses `~/Documents/...` paths only, with no absolute home paths, email addresses or IPs. Run `grep -n '^## '` to confirm the four headings. Run the section 5 scan pattern over the file as well.
9. Delete the temp clones (`rm -rf "$T"`).
10. Gates (no code changed, so they must still pass): `uv run pytest -q` and `uv run ruff check && uv run ruff format --check && uv run mypy`, run in the worktree.
11. `git status --short` in the worktree must show only `docs/handoffs/2026-11-standards-codename.patch` and `docs/walkthroughs/05-codename.md` as new files (the pre-existing story-file modifications belong to the main checkout, not this worktree). Do NOT commit in bushfire-exposure; the orchestrator commits.

## What each check proves
- `apply --check` on a fresh clone shows the patch is applicable by `git am` or `git apply` on the standards repo at the point Jarrod applies it.
- `numstat` equality shows the patch is scoped to the three files, as section 11 requires.
- The scan on the whole patch shows that the tracked patch file will not trip `scripts/scan-identity` from st-a950, which scans whole files.
- The status diff shows the standards working tree is untouched.
- The heading check shows the walkthrough meets the note format.

## Implementation Notes

## Questions
