---
id: st-c679
title: Parse the ABS counts and allocation workbooks
type: feature
epic: st-e0b3
priority: P1
depends_on: []
touches: [docs/walkthroughs/13a-abs-workbooks.md, pyproject.toml, src/fire_exposure/sources/__init__.py, src/fire_exposure/sources/abs_workbooks.py, tests/fixtures/abs/abs_mb_counts_2021.xlsx, tests/fixtures/abs/abs_mb_poa_2021.xlsx, tests/fixtures/abs/make_workbooks.py, tests/test_abs_workbooks.py, uv.lock]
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

## Verified against the worktree (branch for st-c679)

- Absent here: `src/fire_exposure/sources/`, `tests/fixtures/`, `docs/walkthroughs/`. Present: `src/fire_exposure/__init__.py`, `py.typed`, `tests/test_smoke.py`, `pyproject.toml` (`dependencies = []`, dev group mypy/pytest/ruff), `uv.lock`.
- st-5d9c (unmerged) owns `src/fire_exposure/sources/__init__.py`, a single line `"""Data source adapters: parsers and clients for external feeds."""` plus newline. Recreate it byte-identical (checked with `od -c` in that worktree).
- `docs/walkthroughs/README.md` is absent here (lands with st-a950). Its format: `docs/walkthroughs/NN-<slug>.md`, H1 then `## What changed`, `## Why`, `## How to check`, `## Likely questions`.
- Sibling pattern: `env-health/dataplatform/adapters/abs_meshblock.py` at short sha `1756ff1` (openpyxl read-only, header row found by `MB_CODE_2021`, per-sheet loop, footer self-excludes). Adapt with the provenance comment `# Adapted from env-health/dataplatform/adapters/abs_meshblock.py at 1756ff1`. Do not import it. No absolute home paths in tracked files.
- PyPI today: openpyxl 3.1.5, types-openpyxl 3.1.5.x.
- Ambiguity resolved: "3 WA mesh blocks to 2 Postal Areas (one 0872) and 1 to 9797" is read as 4 allocation rows covering all 4 WA fixture mesh blocks (0872, 6430, 6430, 9797). Reported in the walkthrough.

## Design decisions (fixed so batches agree)

- `MbCount` is a frozen slotted dataclass: `mb_code_2021: str, mb_category: str, area_albers_sqkm: float, dwellings: int, persons: int`.
- `AbsLayoutError(ValueError)`. Messages name the missing column, or the sheet and row for bad values.
- `read_mb_counts(path, state_code)` walks every sheet whose name matches `^Table \d+(\.\d+)?$` (case-insensitive). `Contents` and `Explanatory Notes` are ignored. It finds the header row by a cell equal to `MB_CODE_2021` (case-insensitive, stripped). Required columns: `MB_CODE_2021, MB_CATEGORY_NAME_2021, AREA_ALBERS_SQKM, Dwelling, Person, State`. Reading stops at the first row whose code cell is blank or is not 11 alphanumeric characters (blank row or footer text). Rows are kept when the normalised `State` equals `state_code`. Output is sorted by `mb_code_2021`. A duplicate mesh block code across sheets raises `AbsLayoutError`. A sheet with no header raises naming `MB_CODE_2021`. No `Table *` sheets raises `AbsLayoutError`. Non-numeric Dwelling, Person or Area in a kept row raises `AbsLayoutError` with sheet and row. Counts are never defaulted to 0.
- Code text normalisation: str is stripped. int or integral float becomes str(int). For POA codes, int input is zero-padded to 4 (so numeric 872 becomes `0872`).
- `read_mb_poa(path)` reads the first sheet, finds the header by `MB_CODE_2021`, requires `MB_CODE_2021` and `POA_CODE_2021`, stops at the first blank or invalid code, and raises on duplicate mesh block codes. It returns `dict[str, str]`. `9494` and `9797` pass through unchanged.
- openpyxl is opened with `read_only=True, data_only=True` and closed in `finally`. Short rows are guarded by an index check. Call `ws.reset_dimensions()` before iterating, in case the file's dimension tag is wrong.
- Fixture bytes are not reproducible (zip timestamps), so the regeneration test compares parsed rows, per the acceptance criterion.

## Steps

1. Batch 1, fixtures and plumbing
   - `pyproject.toml` and `uv.lock`: `uv add "openpyxl>=3.1,<4"` and `uv add --dev "types-openpyxl>=3.1,<4"`.
   - `src/fire_exposure/sources/__init__.py`, byte-identical to st-5d9c.
   - `tests/fixtures/abs/make_workbooks.py`, plus committed outputs `tests/fixtures/abs/abs_mb_counts_2021.xlsx` and `tests/fixtures/abs/abs_mb_poa_2021.xlsx`.
   - Proof: a one-off openpyxl read shows the sheets, header on row 7, 4 WA rows, 1 Vic row and the footer.
2. Batch 2, parser (TDD)
   - `tests/test_abs_workbooks.py` is written first and seen failing. Then `src/fire_exposure/sources/abs_workbooks.py`.
   - Tests prove:
     - the WA fixture yields the 4 expected rows and not the Vic row;
     - state "2" yields only the Vic row;
     - a moved row gives the same 4 rows;
     - header on row 9, with and without a blank row before the footer, gives the same rows and the footer adds none;
     - codes are `str` and `0872` keeps its zero;
     - numeric State and POA cells normalise;
     - a missing `Dwelling` column raises with `Dwelling` in the message;
     - a missing header raises naming `MB_CODE_2021`;
     - duplicate codes and non-numeric counts raise;
     - `read_mb_poa` returns the 4-entry dict including `9797`;
     - a missing `POA_CODE_2021` raises;
     - running the script into `tmp_path` and parsing gives the same rows as the committed fixtures.
3. Batch 3, walkthrough and gates
   - `docs/walkthroughs/13a-abs-workbooks.md` with the four H2 headings.
   - Run `uv run pytest -q`, `uv run ruff check`, `uv run ruff format --check` and `uv run mypy`. Fix any failures.
   - Workers do not commit.

## Implementation Notes

## Questions
