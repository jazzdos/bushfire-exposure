---
id: st-c679
title: Parse the ABS counts and allocation workbooks
type: feature
epic: st-e0b3
priority: P1
depends_on: []
touches: [src/fire_exposure/sources/abs_workbooks.py, tests/test_abs_workbooks.py, tests/fixtures/abs/make_workbooks.py, tests/fixtures/abs/*.xlsx, pyproject.toml, uv.lock, docs/walkthroughs/13a-*]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---
## Description

Pure Python, no database. S13b loads what these parsers return.

Source layouts (checked 2026-11-20 by opening the real files):

- Counts workbook (`abs_mb_counts_2021`): data sheets `Table 1` to `Table 9` (WA is `Table 5`; NSW, Victoria and Queensland continue on `Table 1.1`, `2.1`, `3.1`; the `Table 9` heading wrongly says ACT), plus `Contents` and `Explanatory Notes`. Header row `MB_CODE_2021 | MB_CATEGORY_NAME_2021 | AREA_ALBERS_SQKM | Dwelling | Person | State` on row 7, footer notes below the data. `Person` is usual residents, and cells are randomly adjusted by ABS. WA has 43,322 mesh blocks, 1,149,491 dwellings and 2,659,569 persons.
- Allocation workbook (`abs_mb_poa_2021`): one sheet, columns `MB_CODE_2021, POA_CODE_2021, POA_NAME_2021, AUS_CODE_2021, AUS_NAME_2021, AREA_ALBERS_SQKM, ASGS_LOCI_URI_2021`, no state field. 14 WA mesh blocks map to cross-border Postal Area `0872`; non-spatial codes `9494` (no usual address) and `9797` (migratory, offshore, shipping) also appear.

Work:

- `src/fire_exposure/sources/abs_workbooks.py`: `read_mb_counts(path, state_code) -> list[MbCount]` (mb_code_2021, mb_category, area_albers_sqkm, dwellings, persons) and `read_mb_poa(path) -> dict[str, str]` (mb_code_2021 to poa_code_2021). Use `openpyxl` in read-only mode (add it as a runtime dependency with an upper bound). Find the header row by its `MB_CODE_2021` cell rather than by row number, and stop at the first row without a mesh block code. Read every `Table *` sheet and keep rows whose `State` equals `state_code`, so a mislabelled or split sheet cannot drop or add rows. Codes stay text. A missing required column raises `AbsLayoutError` naming the column. The caller passes the state code; S13b reads it from `areas.toml`.
- Fixtures: `tests/fixtures/abs/make_workbooks.py` writes, with the real sheet names and columns, a counts workbook with `Contents`, `Table 5` (4 WA rows, header on row 7, a footer row) and `Table 2` (1 Victorian row) sheets, and an allocation workbook mapping 3 WA mesh blocks to 2 Postal Areas (one `0872`) and 1 to `9797`. Commit the script and its output.

## Acceptance Criteria

- [ ] `read_mb_counts` on the fixture with state `"5"` returns the 4 WA rows with their dwellings and persons, and not the Victorian row.
- [ ] A fixture variant with one State 5 row moved onto the `Table 2` sheet returns the same 4 rows.
- [ ] A fixture variant with the header on row 9 returns the same rows, and the footer row adds none.
- [ ] Mesh block codes and `0872` come back as `str` with leading zeros kept.
- [ ] A counts workbook without a `Dwelling` column raises `AbsLayoutError` whose message contains `Dwelling`.
- [ ] Running `make_workbooks.py` into a temporary directory and parsing its output gives the same rows as the committed fixtures.
- [ ] `docs/walkthroughs/13a-abs-workbooks.md` exists with the four walkthrough headings.

## Implementation Plan

## Implementation Notes

## Questions
