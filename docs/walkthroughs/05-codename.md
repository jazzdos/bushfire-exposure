# 05. Registering the fire-exposure codename

## What changed

The new file `docs/handoffs/2026-11-standards-codename.patch` is a one-commit `git format-patch` made in a temporary clone of `~/Documents/standards`. The commit sat on a scratch branch, its subject is `docs: register fire-exposure codename`, its author identity was set explicitly to the jazzdos noreply identity, and it was generated with `--no-signature` so the file has no git version footer. The patch uses the default three lines of context (no `-U<n>` option was needed to keep it clear of the identity scan).

The patch touches three files:

- `STANDARDS.md`: one new registry row in section 4, for `fire-exposure`, device `lux`.
- `inventory/projects.md`: line 1 becomes `updated: 2026-11-20`, and one new row is added. The row has profile research-code, status active, device lux, remote none yet, data paths `~/data/fire-exposure` on lux and `/mnt/data/fire-exposure` on luminosity from milestone M4, and last handoff `?`.
- `CHANGELOG.md`: a new first entry dated 2026-11-20.

Nothing was committed or edited in `~/Documents/standards` itself. The only commit made for this story is the one inside the temporary clone, and the clone's only output is the patch file.

Two small judgement calls:

- The story gave no per-column values for the inventory row, so they were taken from the design doc and from the idiom of the `margarine` row, which is the closest recent row (a fresh research-code project with no remote yet).
- Line 3 of `STANDARDS.md` (version v2, dated 2026-08-22) was left alone, because a section 4 change only needs a CHANGELOG line and not a version bump.

## Why

STANDARDS section 4 says a new project gets a codename by adding a row to the registry and a matching row in `inventory/projects.md` in the same commit. Section 11 repeats the rule. This project needs both rows, and they must land together.

The codename is `fire-exposure` and not `bushfire`, because `bushfire` is already the codename of sw-wa-bushfire-pipeline. The repo folder keeps the name `bushfire-exposure`; the registry row records that mapping.

The standards repo is edited on lux only and by Jarrod, so this repo cannot commit to it. Instead the repo carries a patch, and Jarrod applies it when he merges (handoff H5).

The patch file is tracked in this repo, so it falls under the section 5 identity rule like any other tracked file. That is why the author is the GitHub noreply address, which the rule allows, and why `--no-signature` was used: the default footer is a `-- ` line followed by the local git version string, which adds nothing to the patch and varies by machine.

## How to check

Run these from the root of the bushfire-exposure repo. They never write to `~/Documents/standards`; the clone is a scratch copy.

```bash
P="$PWD/docs/handoffs/2026-11-standards-codename.patch"
T=$(mktemp -d)
git clone ~/Documents/standards "$T/fresh"

# 1. The patch applies cleanly to a fresh clone (expect 0).
git -C "$T/fresh" apply --check "$P"; echo $?

# 2. It touches exactly three files (expect CHANGELOG.md, STANDARDS.md, inventory/projects.md).
git -C "$T/fresh" apply --numstat "$P"

# 3. The registry row and the inventory date line are present.
grep -n '^+| `fire-exposure` |' "$P"
grep -n '^+updated: 2026-11-20' "$P"
```

To apply it for real, on lux, from `~/Documents/standards`:

```bash
git -C ~/Documents/standards am --3way < "$P"
```

`git am --3way` works with the current unstaged changes under `stories/`. It only refuses a dirty index or changes to files the patch touches, and here the index is clean and the patch touches only the three files, so the `stories/` edits and any untracked files are left alone. As a fallback only, run `git apply "$P"` and then commit just the three files (`git add CHANGELOG.md STANDARDS.md inventory/projects.md`). That route drops the author, date and body unless you reuse the patch's commit message (for example with `git commit -F` on the message text from the patch).

After applying:

- Run the identity scan from the repo root of whichever repo you are checking (`scripts/scan-identity`, from story st-a950, once merged). It prints nothing when the rule holds. In the meantime, the STANDARDS section 5 scan can be run over the patch and this note.
- Run `git -C ~/Documents/standards status --porcelain` before and after this story's work (and before applying the patch). The output must be unchanged by this story; only `git am` or `git apply` by Jarrod should change it.

## Likely questions

**Why a patch and not a direct commit to the standards repo?**
The standards repo is edited on lux only and by Jarrod. A session working in the bushfire-exposure worktree has no business committing there. The patch is a reviewable, reversible artifact that Jarrod applies deliberately, and it keeps the standards history in his hands.

**Why a temporary clone and a scratch branch?**
The patch had to be produced by a real commit so that `git format-patch` could emit it with correct headers and a verified diff. Doing that in a throwaway clone means the real standards tree, which is dirty under `stories/`, is never touched, and the scratch branch can be thrown away with the clone.

**Why `fire-exposure` and not `bushfire`?**
`bushfire` already belongs to sw-wa-bushfire-pipeline in the section 4 registry. Codenames must be unique, so this project takes `fire-exposure`. The folder name `bushfire-exposure` is a separate matter and stays as it is.

**Why does luminosity appear only in the notes and not in the Device(s) column?**
The inventory records what exists, and nothing for this project exists on luminosity yet. The data root `/mnt/data/fire-exposure` is only planned there, from milestone M4, so it is recorded in the data path and notes columns and the device column stays `lux`. Story st-66d1 (S24b) adds luminosity to the `projects.md` row through its own standards patch at M4.

**What if standards main moves before the patch is applied?**
Use `git am --3way`, which falls back to a three-way merge when context has shifted. The likeliest conflict is the CHANGELOG, since new entries go at the top. If that fails, run `git apply --check` against the current tree and regenerate the patch from a fresh clone with the same commit.

**Why is the author the noreply address?**
The patch is tracked in this repo, so the section 5 rule applies: tracked files never contain a personal email address. The GitHub noreply address is the identity section 5 prescribes for every committer on every device, and the scan ignores it.
