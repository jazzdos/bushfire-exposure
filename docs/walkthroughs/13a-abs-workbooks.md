# S13a: ABS counts and allocation workbook parsers

## What changed

- `src/fire_exposure/sources/abs_workbooks.py` (new, `src/fire_exposure/sources/__init__.py` added alongside) holds two pure parsers with no database dependency.
  - `read_mb_counts(path, state_code) -> list[MbCount]` reads the Mesh Block counts workbook. Each `MbCount` has `mb_code_2021`, `mb_category`, `area_albers_sqkm`, `dwellings` and `persons`. Output is sorted by mesh block code.
  - `read_mb_poa(path) -> dict[str, str]` reads the Mesh Block to Postal Area allocation workbook and returns mesh block code to `POA_CODE_2021`.
  - `AbsLayoutError` (a `ValueError`) is raised when a workbook does not have the expected layout.
- Counts parsing behaviour:
  - The header row is found by its `MB_CODE_2021` cell, not by a row number.
  - Every `Table *` sheet is read, and rows are kept by their `State` value. A mislabelled or split sheet cannot drop or add rows.
  - A sheet's data block ends at the first row with no valid mesh block code, so footer notes add nothing.
  - Codes stay text. Numeric postal area cells are zero-padded to four digits.
  - A missing required column raises `AbsLayoutError` naming the column.
  - A non-numeric count in a kept row raises `AbsLayoutError` instead of becoming 0. A mesh block code seen twice also raises.
- `pyproject.toml` and `uv.lock`: `openpyxl` added as a runtime dependency, `types-openpyxl` as a dev dependency.
- `tests/fixtures/abs/make_workbooks.py` generates two synthetic workbooks, committed as `abs_mb_counts_2021.xlsx` and `abs_mb_poa_2021.xlsx`. No real ABS data is embedded. Regeneration is compared by parsed rows, because xlsx bytes carry timestamps.
- `tests/test_abs_workbooks.py` has 25 tests covering the parsers and the generator.
- Provenance: the layout handling follows the sibling repo pattern in env-health `abs_meshblock` at 1756ff1. The code here is adapted, not copied.

## Why

- `openpyxl` in read-only mode was chosen over pandas. It adds no heavy dependency and streams large sheets, and the real counts file has tens of thousands of rows.
- The state filter is a column, not a sheet name. In the real file WA is `Table 5`, but NSW, Victoria and Queensland continue on `Table 1.1`, `2.1` and `3.1`, and the `Table 9` heading wrongly says ACT. Sheet names cannot be trusted to hold one state.
- The caller passes `state_code`. The allocation workbook has no state field, and S13b reads the code from `areas.toml`.
- Rejected alternative: hard-coding header row 7 or sheet names. It works on one release and fails silently on the next.
- Truncation guard: a data block ends at the first row without a valid code. After that, any later valid mesh block code raises `AbsLayoutError`, and a header with no data rows raises too, so a blank or malformed row cannot silently cut a sheet short. This covers the counts sheets and the allocation sheet. A malformed row in the last position of a block still ends it unnoticed. No story checks load totals; for reference the real WA file holds 43,322 mesh blocks, 1,149,491 dwellings and 2,659,569 persons.
- Reading of the allocation data:
  - The fixture allocation maps all 4 WA mesh blocks: 3 to two real Postal Areas (one is `0872`) and 1 to `9797`.
  - 14 real WA mesh blocks map to the cross-border Postal Area `0872`.
  - `9494` and `9797` are non-spatial codes. They pass through unchanged and S13b decides how to treat them.
- Person is usual residents. ABS randomly adjusts every count cell, so small values are not exact.

## How to check

Run the story tests:

```
uv run pytest tests/test_abs_workbooks.py -q
```

Expected output: `25 passed`.

Regenerate the fixtures into a temporary directory, not over the committed files:

```
uv run python tests/fixtures/abs/make_workbooks.py "$(mktemp -d)"
```

Expected output:

```
wrote abs_mb_counts_2021.xlsx
wrote abs_mb_poa_2021.xlsx
```

Parse the committed fixtures:

```
uv run python -c "
from fire_exposure.sources.abs_workbooks import read_mb_counts, read_mb_poa
r = read_mb_counts('tests/fixtures/abs/abs_mb_counts_2021.xlsx', '5')
print(len(r))
print(r[0])
p = read_mb_poa('tests/fixtures/abs/abs_mb_poa_2021.xlsx')
print(p['50000010000'], p['50000040000'])
"
```

Expected output:

```
4
MbCount(mb_code_2021='50000010000', mb_category='Residential', area_albers_sqkm=0.0412, dwellings=12, persons=31)
0872 9797
```

## Likely questions

- Why not trust sheet names? The real workbook splits some states over several sheets and mislabels one heading. Filtering on the `State` column does not depend on how sheets are named. A test moves a WA row onto the Victorian sheet and still gets the same 4 rows.
- Why are codes text? Postal Area `0872` loses its leading zero if read as a number, and mesh block codes are identifiers, not quantities. Numeric postal area cells are padded to four digits, so `872` becomes `0872`.
- What happens with the Victorian row? It is read and dropped by the `State` filter when the state code is `5`. Passing `2` returns it alone.
- Why does a non-numeric count raise instead of becoming 0? A 0 would look like a real empty mesh block and understate exposure with no trace. The error names the sheet, row and column. Rows of other states are not parsed, so their cells cannot raise.
- What does `AbsLayoutError` protect against? A moved or renamed header, a missing column, a workbook with no `Table *` sheet, unusable counts, repeated mesh block codes, a sheet with no data rows, and mesh block codes that follow a blank or malformed row. Each case fails with a message instead of returning empty or shifted data.
- Why is the parser pure with no database? It returns typed rows and a dict, so it can be tested against small fixtures. S13b owns loading.
- How does the regeneration test work? It runs the generator into a temporary directory, parses both outputs and compares them with the parsed committed files. Raw bytes differ between runs because xlsx files carry timestamps.
