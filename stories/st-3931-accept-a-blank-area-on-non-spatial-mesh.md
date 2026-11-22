---
id: st-3931
title: Accept a blank area on non-spatial mesh blocks in the ABS counts workbook
type: bug
priority: P1
depends_on: [st-f985]
discovered_from: st-f985
touches: [docs/walkthroughs/41-abs-counts-non-spatial-area.md, src/fire_exposure/sources/abs_workbooks.py, tests/test_abs_workbooks.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
parked_complexity: routine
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

## Questions

- 2026-11-22T05:13:39.266Z: The story says the reader must still refuse a blank or non-numeric Dwelling on every row, but the real 'Mesh Block Counts, 2021.xlsx' has a blank Dwelling on the NOUSUALRESIDENCE row of every state sheet, so that rule cannot hold as written. I copied the workbook from luminosity read-only into a temp dir (since deleted) and read Table 5 with openpyxl. Row 43329 is ('50000009499', 'NOUSUALRESIDENCE', AREA None, Dwelling None, Person 8055, State 5). The same blank Dwelling appears on the NOUSUALRESIDENCE row of Tables 1.1, 2.1, 3.1, 4, 6, 7, 8 and 9. With only the area relaxed, `ref load-abs` would fail on row 43329 with 'missing or non-numeric value in column Dwelling' and still not reach the allocation workbook or the load, so st-83f8 stays blocked. The other findings match the story. The exact non-spatial MB_CATEGORY_NAME_2021 values are 'SHIPPING' (19 rows), 'MIGRATORY' (2), 'OFFSHORE' (2) and 'NOUSUALRESIDENCE' (1), all in upper case, and all have a blank AREA_ALBERS_SQKM. Table 5 runs from the header at row 7 to data row 43329. Row 43330 is blank, row 43331 is 'Cells in this table have been randomly adjusted to avoid the release of confidential data.', row 43332 is blank and row 43333 is '© Commonwealth of Australia 2022'. The existing reader already stops at the first non-code row and ignores these footer rows. Which of these should the story do? (a) Allow a blank Dwelling only on NOUSUALRESIDENCE and store it as 0, which needs no migration because ref.mesh_block.dwellings is an integer column. (b) Allow a blank Dwelling only on NOUSUALRESIDENCE and store it as NULL, which needs a migration to make dwellings nullable and a check that the exposure SQL tolerates NULL. (c) Implement the story exactly as written, refuse the blank Dwelling, let the real-file run stop at row 43329, and file that as a separate story. I recommend (a), with the walkthrough saying that ABS leaves Dwelling blank for the no-usual-address pseudo mesh block, which has no dwellings, and that the blank Dwelling is accepted only for that category.

## Implementation Notes

- 2026-11-22T05:28:49.609Z: Decision (Jarrod, 2026-11-22): option (a), the planner's recommendation. The counts reader accepts a blank Dwelling only on rows whose MB_CATEGORY_NAME_2021 is NOUSUALRESIDENCE and stores it as 0 (no migration; ref.mesh_block.dwellings stays integer NOT NULL). A blank or non-numeric Dwelling on any other category is still refused, and Person is still required on every row. This amends the first acceptance criterion's 'every row' rule for Dwelling. The fixture for the failing-first test includes a NOUSUALRESIDENCE row with blank area and blank Dwelling. The walkthrough says ABS leaves Dwelling blank for the no-usual-address pseudo mesh block, which has no dwellings, and that the blank is accepted only for that category.
- 2026-11-22T06:00:48.198Z: Real-file run (build-flow t2): ref load-abs against read-only copies of the four landed ABS files into a scratch database exited 0 in about 1 minute. ref.mesh_block 43322 rows (5 without geometry), ref.postal_area 385 (2 non-spatial postcodes skipped), 0 geometry repairs. Non-spatial mesh blocks loaded: SHIPPING 19, MIGRATORY 2, OFFSHORE 2, NOUSUALRESIDENCE 1 (dwellings 0, persons 8055). No downstream defect. Scratch database dropped and copies deleted.

## Implementation Plan

## Findings (verified in the worktree)

- `_read_counts_sheet` in `src/fire_exposure/sources/abs_workbooks.py` parses AREA_ALBERS_SQKM, Dwelling and Person with `_number`, which raises on None.
- `MbCount.area_albers_sqkm` is `float`. It is read nowhere in `src/` outside the parser (`src/fire_exposure/load/abs.py` builds rows from mb_code, mb_category, dwellings, persons only). Tests build `MbCount(code, cat, area, dwellings, persons)` positionally, in `tests/test_abs_workbooks.py` (EXPECTED_WA and the state-2 test).
- `ref.mesh_block.dwellings` is `integer NOT NULL CHECK (dwellings >= 0)` (migration 1301); no migration is needed for option (a).
- Footer rows already end the data block: `_mb_code` returns None for the blank row and the footer text rows, and `_require_block_ended` only fails if a valid code follows. The fixture generator `tests/fixtures/abs/make_workbooks.py` writes only a single footer note and no non-spatial rows.
- Next walkthrough number is 41 (latest is 40). Decision recorded: option (a) (blank Dwelling accepted only on NOUSUALRESIDENCE, stored as 0). Choice for `MbCount.area_albers_sqkm`: keep the field and type it `float | None`. Reason: removing it would change the public dataclass for no gain, and the area value is still parsed and available for the spatial rows. Walkthrough must say this.

## Steps

1. Failing tests first (`tests/test_abs_workbooks.py`), run and confirm they fail:
   - Add a helper that writes a WA 'Table 5' sheet (via the existing `_write_sheets` and `COUNTS_HEADER`) with: header at row 7 (rows 1-6 padding), one Residential row, SHIPPING, MIGRATORY, OFFSHORE rows with area None and Dwelling 0 (or a number), a NOUSUALRESIDENCE row `('50000009499', 'NOUSUALRESIDENCE', None, None, 8055, '5')`, then a blank row, the footer 'Cells in this table have been randomly adjusted to avoid the release of confidential data.', a blank row, and '© Commonwealth of Australia 2022'. Note: `_write_sheets` appends rows, so the padding rows must be literal rows. Use valid 11-character codes.
   - Test A: `read_mb_counts` returns all rows; non-spatial rows have `area_albers_sqkm is None`; NOUSUALRESIDENCE has dwellings 0 and persons 8055; footer rows do not break the reader. This fails before the fix with `missing or non-numeric value in column AREA_ALBERS_SQKM`.
   - Test B (parametrised over SHIPPING, MIGRATORY, OFFSHORE, NOUSUALRESIDENCE): a blank area (None and whitespace string) is accepted on each.
   - Test C: blank area on Residential still raises AbsLayoutError naming AREA_ALBERS_SQKM and the sheet; non-numeric text area ('n/a') on Residential raises; non-numeric text area on SHIPPING raises.
   - Test D: blank and non-numeric Dwelling on SHIPPING, MIGRATORY, OFFSHORE and Residential still raise (names Dwelling); non-numeric text Dwelling ('n/a') on NOUSUALRESIDENCE raises; blank Dwelling on NOUSUALRESIDENCE is accepted and stored 0.
   - Test E: blank Person raises on every category including NOUSUALRESIDENCE.
   - Existing tests (including `test_read_mb_counts_raises_naming_sheet_on_unusable_dwelling`, which uses a Residential row with blank Dwelling) must keep passing.
2. Implement in `src/fire_exposure/sources/abs_workbooks.py`:
   - Add `NON_SPATIAL_CATEGORIES: Final = frozenset({"SHIPPING", "MIGRATORY", "OFFSHORE", "NOUSUALRESIDENCE"})` and `NO_DWELLING_CATEGORY: Final = "NOUSUALRESIDENCE"`, with a comment that these are the exact upper-case values read from the real 2021 workbook.
   - Add `_is_blank(value)` (None, or a string that is empty after strip).
   - Change `MbCount.area_albers_sqkm` to `float | None`; update the docstring (None for non-spatial categories, where ABS leaves the area blank).
   - In `_read_counts_sheet`, read the category once; area: None if category in NON_SPATIAL_CATEGORIES and `_is_blank`, else `_number(...)`; dwellings: 0 if category == NOUSUALRESIDENCE and `_is_blank`, else the existing `_number`/round path; persons unchanged.
   - Update the `read_mb_counts` docstring (non-spatial categories may have blank area; NOUSUALRESIDENCE may have blank Dwelling, stored as 0).
3. Add `docs/walkthroughs/41-abs-counts-non-spatial-area.md` with exactly these H2 sections in order: What changed, Why, How to check, Likely questions. Content: the files changed; the four category values and the real facts (WA counts SHIPPING 19, MIGRATORY 2, OFFSHORE 2, NOUSUALRESIDENCE 1, Table 5 header row 7, last data row 43329, footer rows 43331 and 43333); the `float | None` choice and why (field kept, not stored, no reader); blank Dwelling accepted only for NOUSUALRESIDENCE because ABS leaves it blank for the no-usual-address pseudo mesh block, which has no dwellings, stored as 0 with no migration (dwellings stays integer NOT NULL); rejected alternatives (store NULL with a migration; relax every row); Person still required; the real-file run results from step 4. Follow the style of `docs/walkthroughs/40-abs-prj-unquoted-epsg.md`. No absolute home paths, IPs, emails or ssh usernames in tracked files (say 'luminosity' only by host name, as walkthrough 40 does).
4. Real-file exercise (the implementer runs it after the unit tests pass; fills real numbers into the walkthrough): on lux, copy the four landed ABS files read-only from luminosity's `/mnt/data/fire-exposure/raw/` (abs_mb_2021, abs_poa_2021, abs_mb_counts_2021, abs_mb_poa_2021, each under `20261122T042845Z/`, about 304 MB total) into a fresh temp directory outside the repo and verify the sha256 sidecars; create scratch database `exposure_scratch` on the local PostGIS (127.0.0.1:55432 from `scripts/db-up`; never the test database), apply migrations, set `FIRE_EXPOSURE_DATA_ROOT` to a second scratch temp directory, and run `uv run fire-exposure ref load-abs` with the copies (see `tests/test_cli_ref_load_abs.py` `fixture_options()` for the option names). Record the exit code, `ref.mesh_block` and `ref.postal_area` row counts, and the number of non-spatial mesh blocks loaded (`SELECT mb_category, count(*) FROM ref.mesh_block WHERE mb_category IN ('SHIPPING','MIGRATORY','OFFSHORE','NOUSUALRESIDENCE') GROUP BY 1`). Afterwards delete both scratch directories and drop `exposure_scratch`. If a further defect appears (allocation workbook, load, geometry repair), do not fix it; report its exact error text in the final message so it can be filed as its own story, and say so in the walkthrough.
5. Gates: `uv run pytest -q tests/test_abs_workbooks.py tests/test_cli_ref_load_abs.py tests/test_load_abs.py` (db-marked tests need Colima and `scripts/db-up`), `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity` (must print only the known baseline lines under `stories/`). Do not edit `stories/**` or `scripts/scan-identity`. Do not commit.
