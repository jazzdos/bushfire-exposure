---
id: st-3931
title: Accept a blank area on non-spatial mesh blocks in the ABS counts workbook
type: bug
priority: P1
depends_on: [st-f985]
discovered_from: st-f985
touches: [src/fire_exposure/sources/abs_workbooks.py, tests/test_abs_workbooks.py, docs/walkthroughs/41-abs-counts-non-spatial-area.md]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---
## Description

With st-f985's CRS fix applied, `fire-exposure ref load-abs` against copies of the real landed ABS 2021 files gets past the CRS check and then exits 1 with: missing or non-numeric value in column AREA_ALBERS_SQKM, sheet 'Table 5', row 43306: None. The real 'Mesh Block Counts, 2021.xlsx' leaves AREA_ALBERS_SQKM blank for the non-spatial mesh block categories in WA: shipping (19 rows), migratory (2), offshore (2) and no usual address (1), as reported by the st-f985 run. `_read_counts_sheet` in src/fire_exposure/sources/abs_workbooks.py parses AREA_ALBERS_SQKM with `_number`, which refuses None. `MbCount.area_albers_sqkm` is parsed but never stored (ref.mesh_block has no area column) and is not read anywhere else in src/. The sheet also has footer text rows after the data block (around rows 43331 and 43333) that must not break the reader. The test fixtures have no non-spatial rows, so this was never exercised.

Found during st-f985 (ABS .prj unquoted EPSG fix), whose real-file exercise surfaced it. It blocks st-83f8 (first full WA load on luminosity). Shipping and the live load stay in st-83f8.

## Acceptance Criteria

- [ ] The counts reader accepts a blank AREA_ALBERS_SQKM on rows whose MB_CATEGORY_NAME_2021 is one of the non-spatial categories, using the exact category values read from the real workbook (read the landed file read-only on luminosity, or a copy outside the repo). It still refuses a blank or non-numeric area on any other category, and still refuses a blank or non-numeric Dwelling or Person on every row.
- [ ] A test that fails before the fix uses a counts fixture with the real non-spatial category values, a blank area and the real footer row text after the data block.
- [ ] `MbCount.area_albers_sqkm` is typed to allow the missing value, or is removed if nothing reads it; mypy passes either way, and the walkthrough says which was chosen and why.
- [ ] The fixed loader is exercised against the real landed ABS files before closing: `ref load-abs` against copies loaded into a scratch database on lux (never the test database), recording the exit code, ref.mesh_block and ref.postal_area row counts, and how many non-spatial mesh blocks loaded. The copies stay outside the repo and are deleted afterwards, and the scratch database is dropped. Any further defect found is filed as its own story.
- [ ] The two gates pass and scripts/scan-identity prints nothing new.
- [ ] docs/walkthroughs/41-abs-counts-non-spatial-area.md exists with the four walkthrough headings.
