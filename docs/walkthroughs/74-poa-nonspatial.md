# 74 Poa nonspatial

## What changed

- `tests/test_poa_nonspatial.py`: seeds a mesh block with `poa_code_2021` 9797 and no `ref.postal_area` row, runs `compute_exposure` and `build_files`, and asserts what reaches `mart.exposure_daily`, `mart.exposure_current`, the CSV files and `data/exposure_latest.geojson`. It needs the test database.
- `docs/method.md`: the Known limits bullet "Postal Areas without a boundary" now states the confirmed behaviour and cites the test, in place of the sentence saying the repository records no such mart row. It still says no real mart row carrying 9494 or 9797 is recorded, because the test uses seeded data.
- This file.
- No change to `src/` and no migration.
- The number is 74 because st-d8eb holds 73 and st-6881 used 72.

## Why

[Walkthrough 69](69-method.md) (story st-d96e) found while writing `docs/method.md` that a postal area code with no boundary could reach the outputs, and could only say what the code allowed. The test now confirms it.

- `mart.exposure_daily` and `mart.exposure_current` get rows for the code at each radius, with buildings, hotspots and dwellings figures.
- `data/exposure_latest.csv` and `data/history/YYYY-MM-DD.csv` carry the same rows.
- `data/exposure_latest.geojson` has features for the code with a null geometry, because `src/fire_exposure/publish/sql/poa_features.sql` left-joins `ref.postal_area`.
- `data/postal_areas.geojson` does not contain the code.

Options for Jarrod:

- **Exclude.** Drop rows whose code has no `ref.postal_area` row, in the transform or in the publish SQL, and count them in `meta.run` counts the way unassigned buildings are counted.
- **Label.** Keep the rows and add a flag or marker so a reader can tell a row has no boundary.
- **Keep.** Leave the behaviour as it is. The null-geometry feature and the Known limits text stand.

The choice is Jarrod's. No code was changed.

## How to check

```
uv run pytest -q tests/test_poa_nonspatial.py tests/test_method_doc.py
```

Expected: every test passes. The first file needs Colima and `scripts/db-up`.

## Likely questions

- **Why not fix it here?** Which of the three options is right is Jarrod's decision, and this story only characterises the behaviour.
- **Does a real row exist?** The repository does not record one. The 2026-11-22 load skipped 9494 and 9797 in `ref.postal_area`. Whether mesh blocks carry those codes was not queried.
- **What does the map do with a null-geometry feature?** The map in `src/fire_exposure/publish/templates/index.html` draws `data/exposure_latest.geojson` with a fill layer and a line layer. A feature with a null geometry has no shape for those layers, so it is not drawn and cannot be clicked. It stays in the file for anyone who downloads it. This was read from the template and not checked in a browser.
