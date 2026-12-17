---
id: st-7a3d
title: Make scripts/db-up detect a test container that exits at start
type: bug
priority: P3
depends_on: []
discovered_from: st-191c
touches: [scripts/db-up]
exclusive: false
created: 2026-12-16
updated: 2026-12-16
---

## Description

On 2026-12-17 at 07:29 AWST on lux, scripts/db-up ran straight after colima start. docker start fire-exposure-testdb succeeded, but the container exited with code 139 (segmentation fault) within a second and wrote no log line. db-up then polled pg_isready for the full 120 s against a container that had already exited, and reported only "not ready after 120s". A plain docker start a few minutes later worked first time, and so did a fresh container with the same flags, so the crash is intermittent and its cause was not found.

The comment in scripts/db-up is also out of date. It says the amd64 image runs under Rosetta. On lux the host has no Rosetta 2 (arch -x86_64 fails), no rosetta entry is registered in the Colima VM, and the VM boots of 2026-12-06 and 2026-12-08 installed the QEMU handler as well, so the image runs under QEMU although colima.yaml has rosetta: true.

Out of scope for st-191c, which ships no code. Found while preparing its test gates.

## Acceptance Criteria

- [ ] While waiting
- [ ] scripts/db-up checks whether the container is still running; if it has exited it starts it again once and continues waiting
- [ ] If the container exits a second time scripts/db-up stops at once with a non-zero exit and prints the container exit code and its last log lines
- [ ] The scripts/db-up header comment states that the image runs under Rosetta when it is available and under QEMU otherwise
- [ ] A test covers the restart-once path and the second-exit path with a stubbed docker command
- [ ] docs/walkthroughs has a file for this story with the four H2 headings; the test gate and the lint gate pass

## Implementation Plan

## Implementation Notes

## Questions
