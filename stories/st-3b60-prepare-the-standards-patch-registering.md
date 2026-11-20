---
id: st-3b60
title: Prepare the standards patch registering the fire-exposure codename
type: chore
epic: st-6c8f
priority: P2
depends_on: []
touches: [docs/handoffs/2026-11-standards-codename.patch, docs/walkthroughs/05-*]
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

## Implementation Notes

## Questions
