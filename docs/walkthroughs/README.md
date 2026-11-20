# Walkthrough notes

Each story gets one walkthrough note so the project owner can explain and
defend the piece in an interview or review.

## File name

`NN-<slug>.md`, where NN is the two-digit board ref number from
`docs/plans/2026-11-20-story-refs.md` (S02 is 02) and the slug is a short
lowercase description, for example `02-root-triad-and-adrs.md`.

## Sections

Each note has these H2 sections, in this order.

### What changed

The files touched and the behaviour they add, in plain terms.

### Why

The decision made and the alternative that was rejected.

### How to check

Runnable commands, each with the expected output.

### Likely questions

Questions an interviewer or reviewer would ask, with short answers, so the
owner can defend the piece.

The note uses these as `##` headings: `## What changed`, `## Why`,
`## How to check`, `## Likely questions`.

## Process

The worker writes the note in the story branch. The owner is walked through
it before he merges.
