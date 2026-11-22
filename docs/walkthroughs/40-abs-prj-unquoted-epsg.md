# 40 ABS .prj with an unquoted EPSG code

## What changed

- `src/fire_exposure/load/abs.py`: `_PRJ_ROOT_AUTHORITY` now accepts the root `AUTHORITY["EPSG",...]` code either quoted (`"7844"`) or unquoted (`7844`), with optional whitespace after the comma. `read_source_epsg` takes the code from whichever group matched. The root-only anchor is unchanged: the authority must still be the last element, closed by `]]` at the end of the file.
- `tests/test_load_abs.py`: new `REAL_MB_PRJ` and `REAL_POA_PRJ` constants copied from the landed files, and new tests:
  - the unquoted mesh block `.prj` reads as 7844;
  - whitespace variants (trailing newline, spaces inside the authority) still read as 7844;
  - an unquoted root authority for another CRS (4326) is read as 4326 and `expect_epsg` raises `CrsMismatchError`;
  - an unquoted authority that is not the root (the spheroid's 7019) is ignored;
  - the real Postal Area `.prj` (no authority) takes its code from an escaped `WKID` in `.shp.xml`;
  - a db-marked test loads a zip whose mesh block `.prj` is unquoted and which has no `.shp.xml`.

## Why

- The real mesh block `.prj` ends with `AUTHORITY["EPSG",7844]]`, with the code unquoted. The old regex required `"7844"` quoted, so `read_source_epsg` returned None and `expect_epsg` rejected the real file as having no declared CRS. The mesh block zip has no `.shp.xml` to fall back on, so the load could not start.
- The earlier fixtures only used the quoted form, so the tests passed while the real file failed.
- The real Postal Area `.prj` has no authority at all. It relies on the `WKID` in its `.shp.xml`, which the loader already read, so that path needed no change. The new test pins it.
- Rejected: inferring the CRS from the coordinates, or accepting any trailing authority. The root code must still match EPSG 7844 exactly; a file that declares another CRS, or declares nothing, still fails the check.

What ran against the real files, copied read-only from `luminosity` (`/mnt/data/fire-exposure/raw/abs_*`, 304 MB in total, under the 500 MB rule):

- All four copies matched their `.sha256` sidecars.
- `ogrinfo -so -al` on the extracted shapefiles:
  - mesh blocks: layer `MB_2021_AUST_GDA2020`, polygon, 368286 features, 19 fields (`MB_CODE21`, `MB_CAT21`, `SA2_CODE21`, `STE_CODE21`, `AREASQKM21` and others);
  - Postal Areas: layer `POA_2021_AUST_GDA2020`, polygon, 2644 features, 8 fields (`POA_CODE21`, `POA_NAME21`, `AUS_CODE21`, `AREASQKM21`, `SHAPE_Leng`, `SHAPE_Area` and others).
- `read_source_epsg` and `expect_epsg` on both shapefiles, run with `uv run python -I`: both return 7844 and `expect_epsg` passes. Before this change the mesh block file failed here.
- A full `fire-exposure ref load-abs` into a scratch database (`exposure_scratch`, migrated, with `FIRE_EXPOSURE_DATA_ROOT` pointing at a scratch directory) exited 1 after about 9 seconds. It got past the CRS check, then stopped reading the counts workbook with `missing or non-numeric value in column AREA_ALBERS_SQKM, sheet 'Table 5', row 43306: None`. `ref.mesh_block` and `ref.postal_area` both held 0 rows afterwards. This is a separate defect in the counts workbook reader: the non-spatial WA mesh blocks (shipping, migratory, offshore and no usual address) have a blank area. It is filed as story st-3931 and is not part of this story. Shipping and the full real load stay in st-83f8, which now waits on both st-f985 and st-3931.
- The scratch database was dropped and both scratch directories (the copies, the extracted files and the data root) were deleted.

## How to check

```
uv run pytest -q tests/test_load_abs.py -k 'unquoted or real_poa'
```

Expected: the tests pass. The db-marked unquoted zip test needs Colima running and `scripts/db-up` run first.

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

- **Why not infer the CRS from the coordinates?** Coordinates in degrees fit GDA94, GDA2020 and WGS84 alike, and the differences between them are about 1.8 m. The loader's check exists to refuse a file whose declared CRS is not GDA2020, so a guess would defeat it.
- **Why does the Postal Area file already work?** Its `.prj` has no authority, so the loader falls back to the `WKID` in `.shp.xml`, which says 7844. That path was already covered; this story adds a test with the real `.prj` text.
- **What changed for the quoted form?** Nothing. `AUTHORITY["EPSG","4326"]]` and its variants read exactly as before, and the existing tests still pass.
- **Does the check now accept more than EPSG 7844?** No. It reads the code more tolerantly, but `expect_epsg` still requires 7844. A different root code, or no code and no `WKID`, still fails.
- **Why is the real load not part of this story?** The real load also needs shipping and a run on `luminosity`, which stay in st-83f8. This story fixes only the CRS check that blocked the file.
- **Why did the real load still stop?** After the CRS check passed, the counts workbook reader hit a blank `AREA_ALBERS_SQKM` on a non-spatial mesh block (sheet 'Table 5', row 43306). That defect is filed as st-3931. st-83f8 now waits on both st-f985 and st-3931.
