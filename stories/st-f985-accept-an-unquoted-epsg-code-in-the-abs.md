---
id: st-f985
title: Accept an unquoted EPSG code in the ABS .prj root authority
type: bug
priority: P1
depends_on: []
discovered_from: st-83f8
touches: [docs/walkthroughs/40-abs-prj-unquoted-epsg.md, src/fire_exposure/load/abs.py, tests/test_load_abs.py]
exclusive: false
created: 2026-11-22
updated: 2026-11-22
---
## Description

`fire-exposure ref load-abs` exits 1 on the real ABS 2021 mesh block shapefile (MB_2021_AUST_GDA2020.shp) with "no authoritative CRS found in .prj or .shp.xml, expected EPSG:7844". The landed .prj ends with `AUTHORITY["EPSG",7844]]`, with the code unquoted. `_PRJ_ROOT_AUTHORITY` in src/fire_exposure/load/abs.py only matches the quoted form `AUTHORITY["EPSG","7844"]]`. The mesh block zip ships no `<name>.shp.xml` (only `<name>.xml` ISO metadata), so the WKID fallback does not apply. The Postal Area zip passes through its .shp.xml WKID. tests/test_abs_shapes.py builds its fixtures with the quoted form only, so the defect was never exercised.

Found during st-83f8 (first full WA load on luminosity), which cannot continue until this fix is on main and shipped. The four ABS files are already landed in the raw tree on luminosity and meta.fetch_log has their four rows; nothing was loaded into ref. Shipping and the load itself stay in st-83f8; this story only fixes and proves the loader.

## Acceptance Criteria

- [ ] The root-authority check in src/fire_exposure/load/abs.py accepts both `AUTHORITY["EPSG","7844"]]` and `AUTHORITY["EPSG",7844]]` at the end of a .prj, and still refuses any other root code.
- [ ] A test that fails before the fix uses the exact trailing AUTHORITY text of the .prj files in the landed ABS mesh block and Postal Area zips on luminosity (read read-only, for example with `unzip -p`); the raw tree is not modified.
- [ ] A load-path test with a mesh block fixture zip whose .prj uses the unquoted form and that has no .shp.xml gets past the CRS check.
- [ ] The fixed loader is exercised against the real landed ABS files before closing: `ref load-abs` against copies in a scratch database on lux (never the test database), or, if a local toolchain is missing, the pre-load file checks (CRS detection, layer and field discovery) against those copies. The walkthrough records what ran and the result; copies stay outside the repo and are deleted afterwards. Any further defect found is filed as its own story.
- [ ] The two gates pass and scripts/scan-identity prints nothing new.
- [ ] docs/walkthroughs/40-abs-prj-unquoted-epsg.md exists with the four walkthrough headings.

## Implementation Plan

## Verified against the worktree (~/Documents/bushfire-exposure/.worktrees/st-f985)

- `_PRJ_ROOT_AUTHORITY` at src/fire_exposure/load/abs.py:75 is `AUTHORITY\["EPSG","(\d+)"\]\s*\]\s*$`, quoted form only. `read_source_epsg` (line 137) uses `.search(prj.read_text().strip())`, falling back to `<shp>.shp.xml` WKID.
- Read-only inspection on luminosity (`unzip -p`, raw tree untouched) gave the exact real trailing text. Mesh block zip `abs_mb_2021/20261122T042845Z/MB_2021_AUST_SHP_GDA2020.zip` contains MB_2021_AUST_GDA2020.{dbf,prj,shp,shx,xml}, with no .shp.xml. Its .prj is the single line `GEOGCS["GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433],AUTHORITY["EPSG",7844]]`.
- Postal Area zip `abs_poa_2021/20261122T042845Z/POA_2021_AUST_GDA2020_SHP.zip` has a .prj of `GEOGCS["GDA2020",DATUM["GDA2020",SPHEROID["GRS_1980",6378137.0,298.257222101]],PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]` with no AUTHORITY clause. It also has POA_2021_AUST_GDA2020.shp.xml, whose WKID is in the escaped form (`&lt;WKID&gt;7844`), and the existing regex already handles that.
- The committed fixture mesh block .prj (tests/fixtures/abs/shp/mb) is the quoted form with nested authorities, and the fixture mb dir already has no .shp.xml. tests/test_abs_shapes.py asserts that fixture's tail, so leave that fixture and test unchanged.
- Local toolchain is present: ogr2ogr and ogrinfo in /opt/local/bin, and the test PostGIS container `fire-exposure-testdb` is up on 127.0.0.1:55432 (trust auth, DSN `postgresql://postgres@127.0.0.1:55432/postgres`). `scripts/db-up` exists. Latest walkthrough is 39, so the new file is docs/walkthroughs/40-abs-prj-unquoted-epsg.md. The story is not in story-refs.md and needs no entry.
- CLI: `ref load-abs` takes `--mb --poa --counts --allocation --dsn`. It also calls `Paths.from_env()`, which uses FIRE_EXPOSURE_DATA_ROOT, and writes workdir under `<data_root>/interim/abs`. Point that env var at a scratch dir outside the repo so interim files go there.

## Steps

1. RED, in tests/test_load_abs.py (non-db unit tests, next to the other read_source_epsg tests). Add constants `REAL_MB_PRJ_TAIL = 'AUTHORITY["EPSG",7844]]'` and `REAL_MB_PRJ` (the full single-line .prj above), and `REAL_POA_PRJ` (the full no-authority .prj above). Tests:
   - `test_read_source_epsg_reads_unquoted_prj_authority`: writes REAL_MB_PRJ to tmp a.prj, no .shp.xml, expects 7844. Fails before the fix.
   - Same with a trailing newline, and with `AUTHORITY["EPSG", 7844] ]` (whitespace tolerated like the quoted form).
   - `test_read_source_epsg_refuses_other_unquoted_root_code`: `...AUTHORITY["EPSG",4326]]` gives 4326, so `expect_epsg` raises `CrsMismatchError` naming EPSG:4326.
   - `test_read_source_epsg_ignores_mid_string_unquoted_authority`: an unquoted authority not at the end (for example `AUTHORITY["EPSG",7019],PRIMEM[...]]` with no root authority) returns None, so the end-anchor still holds.
   - `test_real_poa_prj_has_no_authority_so_xml_wkid_applies`: REAL_POA_PRJ plus a .shp.xml with the escaped form `<m><peXml>&lt;G&gt;&lt;WKID&gt;7844&lt;/WKID&gt;&lt;LatestWKID&gt;7844&lt;/LatestWKID&gt;&lt;/G&gt;</peXml></m>` gives 7844.
   Run `uv run pytest -q tests/test_load_abs.py -k read_source_epsg` and confirm the unquoted tests fail for the right reason (None returned).
2. RED, db load-path test in tests/test_load_abs.py (marked `@pytest.mark.db`, reuses `prepared`, `copy_shapes`, `_zip_components`, `fixture_args`, `load_abs`): `test_zip_with_unquoted_prj_and_no_shp_xml_passes_the_crs_check`. Copy the shapes, overwrite `mb/MB_2021_AUST_GDA2020.prj` with REAL_MB_PRJ, build mb.zip from the mb dir (it has no .shp.xml, assert that in the test), and build poa.zip as the existing tests do. Call `load_abs(db_dsn, **fixture_args(mb_shapefile=mb_zip, poa_shapefile=poa_zip, workdir=tmp_path/"work"))`. Assert `result.action == "loaded"` and the mesh block row count is 4. Before the fix it raises `CrsMismatchError`. Run it to see it fail (the local PostGIS is up).
3. GREEN, in src/fire_exposure/load/abs.py: change the regex to accept a quoted or unquoted code. Use `re.compile(r'AUTHORITY\["EPSG",\s*(?:"(\d+)"|(\d+))\s*\]\s*\]\s*$')`, and have `read_source_epsg` take `match.group(1) or match.group(2)`. Keep the end anchor and the "last authority wins" behaviour. Update the nearby docstring and the module docstring item 6 only if needed so they say both code forms are accepted. Re-run the step 1 and 2 tests, then `uv run pytest -q tests/test_load_abs.py tests/test_abs_shapes.py tests/test_cli_ref_load_abs.py`.
4. Real-file exercise (see task prompt): copy the four landed files from luminosity to a scratch dir outside the repo (about 304M, under the 500 MB rule; raw tree is only read via scp or ssh), create a scratch database, run `ref load-abs` against the copies, record the outcome. If it hits another defect, file it as its own story and do not fix it here. Drop the scratch DB and delete the copies afterwards.
5. Walkthrough docs/walkthroughs/40-abs-prj-unquoted-epsg.md with the four H2 headings (What changed, Why, How to check, Likely questions). It records the real tails, what ran against real files and the result.
6. Gates: `uv run ruff check && uv run ruff format --check && uv run mypy`, and `scripts/scan-identity` must print only its known baseline lines (stories/st-445e and stories/st-6527). Do not edit stories/** or scripts/scan-identity. Do not commit. Do not run the full test suite.

## What the tests prove

- Unit tests: the unquoted root authority is read, other root codes are still refused, and the end anchor and POA XML fallback are unchanged.
- DB test: a mesh block zip shaped like the real one (unquoted .prj, no .shp.xml) gets past the CRS check and loads through the real zip and ogr2ogr path.
- Real-file run: the actual ABS 2021 files get past CRS detection and layer and field discovery, and into a full load if the toolchain allows.

## Implementation Notes

- 2026-11-22T04:40:29.435Z: Real-file run (build-flow t2): all four landed ABS files copied read-only from luminosity, sha256 matched. Mesh block 368286 features and Postal Area 2644 features both read as EPSG 7844 with the fix. ref load-abs then exited 1 in the counts workbook: blank AREA_ALBERS_SQKM on non-spatial WA mesh blocks (sheet Table 5, row 43306). Filed as st-3931 (depends on this story; st-83f8 now depends on both). Scratch database dropped and copies deleted.
