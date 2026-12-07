# 35 README

## What changed

- `README.md` (rewritten): the sections What and why, Data sources and licences, Architecture (a Mermaid flowchart and five bullets), Exposure method and limits, Run it locally (with an optional Live data subsection and the repo gates), Query plan, Map, Decisions and Licence.
- `docs/images/live-site.png` (new): a screenshot of the live map, 174041 bytes, showing UTC day 2026-12-06. It was taken on 2026-12-08.
- `tests/test_readme_links.py` (new): checks the README sections, that every relative link and the screenshot are git-tracked files, the screenshot size, and the identity rules (no IPv4 other than the demo line, no email, no MAP_KEY value).
- `tests/test_readme_walkthrough.py` (new): checks this file's title, headings, and identity rules.
- `docs/walkthroughs/35-readme.md` (new): this file.
- No code, SQL or migration changed. Nothing was shipped and there was no luminosity, ssh, S3 or CloudFront action. The only network read was a GET of the public site for the screenshot.

## Why

- Design section 3 item 7 says v1 is done when the README covers what, why and how to run, with source licences, an architecture diagram and an `EXPLAIN ANALYZE` of the main join.
- The Query plan section quotes the plan from story S20 (exposure query plans) because the note holds the full text and the README needs an excerpt. It then says the dissolved form was rejected for dense dates and that production keeps the `ST_DWithin` pair form with the `mesh_block` join moved after the DISTINCT step (st-845d). Quoting only the S20 winner would leave a reader with a conclusion the code no longer follows.
- The demo runs from the golden fixture so that a visitor needs no network access and no FIRMS MAP_KEY. The offline claim is covered by `test_demo_makes_no_network_call_and_prints_6558` in `tests/test_golden_run.py`, which patches sockets.
- `tests/test_readme_links.py` resolves links against `git ls-files`. A file that exists only in the working tree would pass a plain existence check and then be a dead link for anyone who clones.
- The screenshot is dated in its caption and in the text because the live page changes daily and a visitor would otherwise take it for the current state.

## How to check

The three commands in Run it locally, run in a fresh clone with Colima up and `FIRMS_MAP_KEY` unset. The clone was made with `git clone` of this worktree, so it holds HEAD and not the staged README. That is fine because the commands, `scripts/db-up` and the golden fixture are already on main. Each command ran with `env -u FIRMS_MAP_KEY`, and the shell showed `FIRMS_MAP_KEY=unset`.

```
uv sync
scripts/db-up
uv run fire-exposure demo
```

| Command | Exit | Time |
| --- | --- | --- |
| `uv sync` | 0 | 1 s |
| `scripts/db-up` | 0 | under 1 s (the test database was already up) |
| `uv run fire-exposure demo` | 0 | 11 s |

`scripts/db-up` printed nothing. The demo wrote nothing to stderr. Its full stdout, which begins as the README shows (the demo covers 2021-02-01 to 2021-02-03, the days with exposed buildings in the fixture window):

```
date        postal area  radius  buildings exposed  hotspots
2021-02-01  6082     5000 m    4 buildings  149 hotspots
2021-02-01  6082    10000 m   36 buildings  720 hotspots
2021-02-01  6083     1000 m    1 buildings   56 hotspots
2021-02-01  6083     5000 m   42 buildings  610 hotspots
2021-02-01  6083    10000 m   42 buildings  720 hotspots
2021-02-01  6556     5000 m   18 buildings  137 hotspots
2021-02-01  6556    10000 m  202 buildings  656 hotspots
2021-02-01  6558     1000 m   19 buildings    7 hotspots
2021-02-01  6558     5000 m   70 buildings  307 hotspots
2021-02-01  6558    10000 m   71 buildings  687 hotspots
2021-02-01  6560     5000 m    1 buildings   34 hotspots
2021-02-01  6560    10000 m    4 buildings  271 hotspots
2021-02-02  6082     5000 m    4 buildings   12 hotspots
2021-02-02  6082    10000 m   36 buildings   24 hotspots
2021-02-02  6083     1000 m    1 buildings    1 hotspots
2021-02-02  6083     5000 m   42 buildings   24 hotspots
2021-02-02  6083    10000 m   42 buildings   24 hotspots
2021-02-02  6556    10000 m  174 buildings   22 hotspots
2021-02-02  6558     5000 m   30 buildings    3 hotspots
2021-02-02  6558    10000 m   71 buildings   22 hotspots
2021-02-03  6082     5000 m    4 buildings    7 hotspots
2021-02-03  6082    10000 m   35 buildings   14 hotspots
2021-02-03  6083     5000 m   31 buildings   14 hotspots
2021-02-03  6083    10000 m   42 buildings   14 hotspots
2021-02-03  6556     5000 m   18 buildings    2 hotspots
2021-02-03  6556    10000 m  175 buildings   10 hotspots
2021-02-03  6558     5000 m   30 buildings    6 hotspots
2021-02-03  6558    10000 m   71 buildings   13 hotspots
2021-02-03  6560    10000 m    4 buildings    5 hotspots
database demo on 127.0.0.1:55432
```

The README sample is the first three lines of this output plus the last line. Nothing was removed from the output. The clone was deleted afterwards.

Gates, run in this worktree:

```
uv run pytest -q tests/test_readme_links.py tests/test_readme_walkthrough.py
uv run ruff check && uv run ruff format --check && uv run mypy
scripts/scan-identity
```

Results:

- The two new test files: `10 passed in 0.04s`.
- `ruff check`: `All checks passed!`. `ruff format --check`: `275 files already formatted`. `mypy`: `Success: no issues found in 53 source files`.
- `scripts/scan-identity`: printed nothing, exit 0.
- The full suite, `uv run pytest -q` against the test database on lux: `1352 passed, 1 skipped, 3 deselected, 1 warning in 1273.60s (0:21:13)`, exit 0. The warning is a Dagster preview warning on `AssetCheckSpec` with `partitions_def`.

## Likely questions

- **Why is the screenshot dated?** The live page updates daily and shows one UTC day. The caption says UTC day 2026-12-06 and the taken-on date is 2026-12-08, so a reader can tell it is a record and not the current figure.
- **What do I do when the screenshot goes stale?** Take a new one of the live site, replace `docs/images/live-site.png` (the test caps it at 500000 bytes), and update the two dates in the Map section. Nothing else in the README depends on it.
- **Why does the README say "NASA's notice" about Terra MODIS?** The 2026-12-01 end date for Terra MODIS comes from a NASA notice and the pipeline does not observe it. The wording names the source so the README does not assert it as its own finding. The design doc records Aqua continuing and the latest projection as September 2027.
- **Why does the demo not run live data?** Live data needs a MAP_KEY, a network and for the reference loads about 1 GB of OSM. A visitor cannot be asked for that to see output, and a live run changes day to day, so it could not be compared with a stored result. The Live data subsection lists the commands for those who want them.
- **Does the Mermaid diagram render on GitHub?** It uses plain `flowchart LR` syntax with subgraphs, which GitHub renders. It was not rendered on GitHub for this story, because the branch is not pushed. If the diagram fails to render, the bullets under it carry the same content.
- **Why does the demo output start on 2021-02-01 when the fixture starts on 31 January?** The table lists only date, Postal Area and radius rows with exposed buildings. The fixture covers 31 January to 6 February, and the output has rows for 2021-02-01 to 2021-02-03 only.
- **Is the MAP_KEY anywhere in the README or this file?** No. The README shows `<your key>` as a placeholder, and `tests/test_readme_links.py` fails on any `MAP_KEY=` assignment that is not a `<placeholder>`.
