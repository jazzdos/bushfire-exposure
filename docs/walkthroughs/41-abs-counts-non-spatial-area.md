# 41 ABS counts with blank area on non-spatial mesh blocks

## What changed

- `src/fire_exposure/sources/abs_workbooks.py`:
  - new constants `NON_SPATIAL_CATEGORIES` (SHIPPING, MIGRATORY, OFFSHORE, NOUSUALRESIDENCE) and `NO_DWELLING_CATEGORY` (NOUSUALRESIDENCE);
  - `read_mb_counts` accepts a blank `AREA_ALBERS_SQKM` on the four non-spatial categories and returns an area of None for them;
  - a blank `Dwelling` is accepted only on NOUSUALRESIDENCE and is stored as 0;
  - `MbCount.area_albers_sqkm` is now typed `float | None`;
  - a new `_is_blank` helper treats None and whitespace-only text as blank; the docstrings describe the rule.
- `tests/test_abs_workbooks.py`: new tests built on a sheet laid out like the real 'Table 5' (padding rows, header on row 7, the real footer text):
  - a mixed sheet with Residential and all four non-spatial categories, with blank cells and the footer, reads as expected;
  - a blank (None or whitespace) area is accepted on each of the four categories;
  - a blank, whitespace or text area on Residential raises, and a text area on a non-spatial category raises;
  - a blank, whitespace or text Dwelling on SHIPPING, MIGRATORY, OFFSHORE or Residential raises, and a text Dwelling on NOUSUALRESIDENCE raises;
  - a blank Dwelling on NOUSUALRESIDENCE is stored as 0 and its Person count is kept;
  - a blank Person raises on every category, NOUSUALRESIDENCE included.

## Why

- The real `Mesh Block Counts, 2021.xlsx` WA sheet ('Table 5') has header row 7 and last data row 43329. Its non-spatial rows use these exact upper-case `MB_CATEGORY_NAME_2021` values and all have a blank `AREA_ALBERS_SQKM`: SHIPPING 19 rows, MIGRATORY 2, OFFSHORE 2, NOUSUALRESIDENCE 1. The old reader required a number in every area cell, so the real load stopped at the first of them (row 43306). Rows 43331 and 43333 are footer text, which the reader already ignores because it is not a mesh block code. The new tests include that footer.
- ABS also leaves `Dwelling` blank on the no-usual-address pseudo mesh block (NOUSUALRESIDENCE, code 50000009499). It is not a place, so it has no dwellings; its 8055 persons are the people with no usual address. The blank is accepted only for that category and stored as 0. No migration is needed, because `ref.mesh_block.dwellings` stays `integer NOT NULL`.
- `Person` is still required on every row. The area is still refused when blank on any other category, so a damaged cell on a Residential row still stops the load.
- `MbCount.area_albers_sqkm` was kept and typed `float | None`, not removed. The dataclass shape stays stable and spatial rows still carry their area. Nothing in `src/` reads it and `ref.mesh_block` has no area column, so keeping it costs nothing.
- Rejected: storing NULL dwellings, which needs a migration and a nullable column that every consumer would then have to handle; and relaxing the check for every row, which would let a damaged cell on a real mesh block load without notice.
- The owner chose the narrower Dwelling rule on 2026-11-22. It amends the story's first acceptance criterion ("every row") for `Dwelling` only.

What ran against the real files, copied read-only from `luminosity` (`/mnt/data/fire-exposure/raw/abs_*`, 304 MB in total, under the 500 MB rule):

- All four copies matched their `.sha256` sidecars.
- A full `fire-exposure ref load-abs` into a scratch database (`exposure_scratch`, migrated with the project's runner, with `FIRE_EXPOSURE_DATA_ROOT` pointing at a scratch directory) exited 0 in about 1 minute. It printed:
  - `loaded edition ASGS Edition 3 state 5`
  - `mesh blocks: 43322 (5 without geometry)`
  - `postal areas: loaded 385 of 387 selected; skipped: 9494, 9797`
  - `geometry repairs: 0`
- Row counts: `ref.mesh_block` 43322, `ref.postal_area` 385.
- Non-spatial mesh blocks loaded, by category: MIGRATORY 2, NOUSUALRESIDENCE 1, OFFSHORE 2, SHIPPING 19 (24 in all, matching the workbook).
- The NOUSUALRESIDENCE row (50000009499, postal code 9494, no geometry) loaded with 0 dwellings and 8055 persons.
- No downstream defect was found: the allocation workbook, the load and the geometry repair step all completed.
- The scratch database was dropped and both scratch directories (the copies and the data root) were deleted.

## How to check

```
uv run pytest -q tests/test_abs_workbooks.py
```

Expected: all tests in the file pass.

```
uv run pytest -q
```

Expected: the whole suite passes (the final verification stage runs this).

```
uv run ruff check && uv run ruff format --check && uv run mypy
```

Expected: ruff and mypy report nothing wrong.

```
scripts/scan-identity
```

Expected: prints only the known baseline lines from the `stories/st-445e` and `stories/st-6527` board files, and nothing else.

## Likely questions

- **Why is a blank Dwelling allowed on one category only?** The blank was observed only on NOUSUALRESIDENCE, and that block has no dwellings by definition. On SHIPPING, MIGRATORY and OFFSHORE the real file carries a number (the real load passed with a blank still refused there), and on spatial rows a blank would mean a damaged cell, so those still raise.
- **Why is the area not stored?** `ref.mesh_block` has no area column and nothing reads one. Distances and areas are computed from the geometry in EPSG:9473 (ADR 0003), so the workbook area is not needed. The field stays on `MbCount` so the reader's output shape does not change.
- **Why not store NULL dwellings?** It needs a migration, and the column is `NOT NULL` so that sums and the exposure SQL never meet a NULL. Since the block has no dwellings, 0 is the true value.
- **Does the exposure SQL cope?** Yes. `src/fire_exposure/sql/transforms/exposure_daily.sql` filters `m.dwellings > 0`, so the 0 on the NOUSUALRESIDENCE block is skipped. That block has no geometry in any case.
- **Why is the real load separate from st-83f8 shipping?** This story fixes the counts reader and checks the result once against the real files in a scratch database. Shipping the load on `luminosity` stays in st-83f8, which was waiting on this story and st-f985.
