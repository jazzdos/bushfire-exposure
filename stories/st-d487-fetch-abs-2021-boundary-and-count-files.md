---
id: st-d487
title: Fetch ABS 2021 boundary and count files with a size estimate
type: feature
epic: st-e0b3
priority: P1
depends_on: [st-a950, st-c264, st-c36a]
touches: [src/fire_exposure/budget.py, src/fire_exposure/sources/abs.py, src/fire_exposure/cli/ref_fetch_abs.py, data/SOURCES.md, tests/test_budget.py, tests/test_abs_fetch.py, docs/walkthroughs/12-abs-fetch.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

- `src/fire_exposure/budget.py` (pattern: `~/Documents/accu-tracker/src/accu_tracker/budget.py`): HEAD each URL, sum Content-Length, print the estimate, and refuse to download above a threshold (default 200 MB) unless `--yes`. A missing size counts as over.
- `src/fire_exposure/sources/abs.py`: the four files below, checked 2026-11-20. ASGS Edition 4 (July 2026) is now the ABS "latest release", but Census 2021 counts belong to Edition 3 mesh blocks, so pin the Edition 3 and `/2021/` URLs and never use `latest-release` links. Base `https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs/edition-3-july-2021-june-2026/access-and-downloads`. Bodies land through `landing.store_raw`.

  | Dataset | URL | Size |
  | --- | --- | --- |
  | `abs_mb_2021` | `<base>/digital-boundary-files/MB_2021_AUST_SHP_GDA2020.zip` | about 217 MB |
  | `abs_poa_2021` | `<base>/digital-boundary-files/POA_2021_AUST_GDA2020_SHP.zip` | about 53 MB |
  | `abs_mb_counts_2021` | `https://www.abs.gov.au/census/guide-census-data/mesh-block-counts/2021/Mesh%20Block%20Counts%2C%202021.xlsx` | about 14 MB |
  | `abs_mb_poa_2021` | `<base>/allocation-files/POA_2021_AUST.xlsx` | about 18 MB |

  The shapefiles are used because the only GeoPackages are 505 MB and 671 MB bundles.
- CLI: `fire-exposure ref fetch-abs [--yes]`.
- Add one row per ABS dataset to the tracked `data/SOURCES.md` (URL, licence, attribution; sha256 and retrieved stay blank until S25).
- Tests use the fake opener. Do not run the real download on lux.

## Acceptance Criteria

- [ ] With fake HEAD responses totalling 300 MB, `fetch-abs` without `--yes` exits non-zero before any GET and prints the estimate in MB.
- [ ] With `--yes`, each fake body lands under `raw/<dataset>/<as_of>/` and gets a `meta.fetch_log` row (db test).
- [ ] A missing Content-Length counts as over the threshold.
- [ ] `data/SOURCES.md` has one row for each of the four ABS datasets with URL, licence and attribution, and the walkthrough cites the ABS pages for the licence.
- [ ] No URL in `src/fire_exposure/sources/abs.py` contains `latest-release`.
- [ ] A live test (`live` marker) HEADs each real URL and expects HTTP 200.
- [ ] `docs/walkthroughs/12-abs-fetch.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
