# 60 Emergency WA notice

## What changed

Both published pages, `index.html` and `status.html`, now show a notice that the data are satellite hotspots up to about a day old and not fire warnings, with a link to Emergency WA (https://www.emergency.wa.gov.au/) for current incidents and warnings.

- `src/fire_exposure/publish/render.py` adds `EMERGENCY_WA_URL` and `emergency_notice_html()`. `index_html` and `status_html` both pass its result in as the `__EMERGENCY_NOTICE__` placeholder.
- `src/fire_exposure/publish/templates/index.html` has the placeholder in the header, after the date and window lines and before the muted line. It also has the `.emergency` CSS rule.
- `src/fire_exposure/publish/templates/status.html` has the placeholder straight after the `Pipeline status` heading, and the same `.emergency` rule.
- Tests: three new tests at the end of `tests/test_publish.py` and `tests/test_emergency_wa_walkthrough.py`.
- `docs/walkthroughs/60-emergency-wa-notice.md` is this note.

Nothing was shipped and nothing was run on luminosity. The live site picks the notice up on a later ship and site run.

## Why

FIRMS hotspots come only from satellite passes. Cloud or smoke can hide a fire. The feed also includes stubble, prescribed and industrial burns, and low-confidence detections are dropped. The data are loaded once a day (02:17Z, whole UTC days), so the newest data is about a day old. Emergency WA shows live DFES incidents and warnings, so readers who want to know what is burning now need to go there.

The older muted line, "Counts are buildings from OpenStreetMap near passing hotspots, not warnings.", was kept. It says the same thing in less prominent form and an existing test checks it.

The notice is one shared function, so the two pages cannot drift apart. A plain link needs no CloudFront or CSP change.

## How to check

- `uv run pytest -q tests/test_publish.py tests/test_emergency_wa_walkthrough.py` (expected: pass).
- `uv run ruff check && uv run ruff format --check && uv run mypy` (expected: clean).
- `scripts/scan-identity` (expected: no output).

## Likely questions

- Why not pull a live warnings feed? The site is static and built once a day from the database. A live feed would add a runtime dependency and a CSP change, and a link gets readers to the authoritative source.
- Why above the map? Readers see it before they read any count or look at a hotspot.
- Do the CSV and GeoJSON files change? No. Only the two HTML pages change.
- Why is the old muted line still there? It says the same thing in short form and `test_index_page_strings` asserts it.
