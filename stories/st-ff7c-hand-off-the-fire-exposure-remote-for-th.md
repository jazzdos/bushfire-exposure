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

## Implementation Notes

## Questions
