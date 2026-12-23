# Walkthrough 02: project triad, LICENSE, ADRs and docs tree

## What changed

- Root triad: `CLAUDE.md` (five lines), `AGENTS.md` and `README.md`.
- `LICENSE`, the MIT licence for code.
- Four ADRs in `docs/decisions/`: 0001 Dagster OSS over Airflow, 0002 PostGIS with plain SQL and no dbt, 0003 EPSG:9473 for storage and distance, 0004 publish per-postcode aggregates only.
- The docs tree: `docs/decisions/`, `docs/walkthroughs/` (with its README), `docs/handoffs/`, `docs/research/` and `docs/ops-log.md`.
- A `.gitignore` pattern that ignores raw and derived files under `data/` while keeping `data/SOURCES.md` tracked.
- `data/SOURCES.md`, the source register, empty until the first source is used.
- `scripts/scan-identity` and `tests/test_scan_identity.py`, the identity scan and its test.

## Why

STANDARDS section 5 requires an identity scan over tracked files, section 6 sets the instruction-file triad, and section 7 covers licensing and the docs layout.

`CLAUDE.md` is only the three-line header plus `@AGENTS.md`. The shared rules live in one file that every agent reads, so there is no second copy to drift. The pillar `claude-md` allows an optional Claude-only section, and none is needed yet.

The STANDARDS command already ignores bare `/Users/`, the `/Users/<name>` placeholder, the commit trailer address and the GitHub noreply suffix. The script adds one filter that drops output whose match is exactly the IPv4 loopback address or the any-address. Nothing else is allowlisted, so any other email, IP address or absolute home path fails the scan. A broader allowlist would let a real leak through.

The script fails closed: outside a git repo, or when a tracked file cannot be read, it exits 2 instead of reporting a clean scan. Exit 1 means findings, exit 0 means clean.

The script writes the home-directory alternative of the STANDARDS regex as a one-character class, so the script does not match its own text. The set of strings the regex matches is unchanged.

## How to check

Run each command from the repo root.

```text
head -3 CLAUDE.md
```

Prints `profile: research-code`, `status: active` and the standards line.

```text
wc -l < CLAUDE.md
```

Prints `5`.

```text
head -1 LICENSE
```

Prints `MIT License`.

```text
ls docs/decisions
```

Lists the four ADR files, 0001 to 0004.

```text
git check-ignore -q data/raw/x; echo $?
git check-ignore -q data/SOURCES.md; echo $?
```

Prints `0` (ignored) then `1` (not ignored).

```text
scripts/scan-identity; echo $?
```

Prints `0` and nothing else.

```text
uv run pytest -q tests/test_scan_identity.py
```

Reports all tests passed.

## Likely questions

- Why Dagster over Airflow, and what does the Prefect acquisition change? Dagster is lighter on a shared host and its core model is one partition per day with backfills. Prefect announced its acquisition of Dagster Labs on 2026-07-13, and the OSS project continues under its existing licence. Orchestration is a thin layer over a plain Python CLI, so a later switch to Airflow touches one module and a compose file.
- Why plain SQL and not dbt? It is the fewest layers and the strongest PostGIS evidence. Numbered SQL files and migrations are run by Python. dbt is already shown in another portfolio repo.
- Why EPSG:9473, and how large is the scale error? It is a metric CRS covering Australia without zone changes and matches the ABS datum. The scale error is 0.9% at Perth, 1.24% at 27 degrees S and 1.40% at 13.5 degrees S, at most about 140 m at 10 km and below the 375 m VIIRS pixel. The stock PostGIS image lacks the 9473 row in `spatial_ref_sys`, so registration is pending an open question on story S01.
- Why publish only per-postcode aggregates? Building-level rows are internal. Aggregates are public under ODbL, which satisfies OSM share-alike and fixes the publishing posture early.
- Why does `CLAUDE.md` have no content of its own? It holds the header and an import of `AGENTS.md`, so shared rules live in one place and cannot drift between files.
