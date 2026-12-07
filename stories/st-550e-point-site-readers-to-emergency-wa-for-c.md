---
id: st-550e
title: Point site readers to Emergency WA for current warnings
type: feature
epic: st-074d
priority: P1
depends_on: []
discovered_from: st-168e
touches: [docs/walkthroughs/60-emergency-wa-notice.md, src/fire_exposure/publish/render.py, src/fire_exposure/publish/templates/index.html, src/fire_exposure/publish/templates/status.html, tests/test_emergency_wa_walkthrough.py, tests/test_publish.py]
exclusive: false
created: 2026-12-07
updated: 2026-12-07
---
## Description

Raised by Jarrod on 2026-12-07 after comparing the live site with Emergency WA. The site shows NASA FIRMS satellite hotspots loaded once a day (02:17Z, whole UTC days, so the newest data is about a day old), counted against nearby buildings. Emergency WA (https://www.emergency.wa.gov.au/) shows live DFES incidents and warnings. The two differ by design: hotspots come only from satellite passes, can be hidden by cloud or smoke, include stubble, prescribed and industrial burns, and drop low-confidence detections. The only notice on the site today is one muted line in `src/fire_exposure/publish/templates/index.html` ("Counts are buildings from OpenStreetMap near passing hotspots, not warnings.") and it does not send readers to Emergency WA. Out of scope for st-168e, which only confirms the live site.

## Acceptance Criteria

- [ ] The rendered `index.html` shows, above the map and not in the muted style, a notice that the data are satellite hotspots up to about a day old and not fire warnings, with a link to https://www.emergency.wa.gov.au/ for current incidents and warnings.
- [ ] The rendered `status.html` carries the same notice and link.
- [ ] A test renders both pages and asserts the notice text and the exact Emergency WA link, and the existing publish tests still pass.
- [ ] `docs/walkthroughs/60-emergency-wa-notice.md` exists with the four walkthrough headings in order.

## Implementation Plan

## Verified against the worktree (.worktrees/st-550e)

- Templates are `src/fire_exposure/publish/templates/index.html` and `status.html`. `src/fire_exposure/publish/render.py` fills them with `_fill`, a one-pass `__NAME__` regex substitution that raises KeyError on an unknown placeholder, so every new placeholder must be supplied by both `index_html` and `status_html`.
- `index.html` header today: `__HEADER__`, `__NOTICE__` (window line or no-data line), then `<p class="muted">Counts are buildings from OpenStreetMap near passing hotspots, not warnings.</p>`. The `header` block sits above `#controls` and `#mapwrap`, so a notice placed in the header is above the map.
- Existing pure tests (no DB) in `tests/test_publish.py`: `make_snapshot(**overrides)`, `visible_text(page)`, `hotspot_row()`, `DAY`, and `test_index_page_strings`, which asserts `"not warnings"` appears in the visible index text. That test must keep passing, so the existing muted line stays unchanged. It says the same thing as the new notice (not warnings), so the two do not conflict. No test file exists for status html besides `test_status_html_escapes_and_is_deterministic` and `test_status_pure_with_nothing` (pure, via `status_html(make_snapshot())`).
- Walkthrough heading test pattern: `tests/test_site_walkthrough.py`. Walkthrough 60 does not exist (latest is 58); `docs/walkthroughs/README.md` defines the four H2 headings in order.
- No `stories/` or luminosity/ship/S3 action is involved. Agents do not commit.

## Steps

1. Tests first (red). Append to `tests/test_publish.py`:
   - `test_index_page_emergency_wa_notice`: render `index_html(make_snapshot(latest_date=DAY, hotspots=[hotspot_row()]))`, also `index_html(make_snapshot())` (no-data case). For each page assert: the exact anchor `<a href="https://www.emergency.wa.gov.au/">Emergency WA</a>` is in the page; visible text contains the notice sentences ("satellite hotspots", "about a day old", "not fire warnings", "current incidents and warnings"); the notice element has `id="emergency-wa-notice"` and `class="emergency"` and does not carry the `muted` class; its position in the page is before `id="mapwrap"` and before `id="controls"`; the notice link occurs exactly once (no duplicate).
   - `test_status_page_emergency_wa_notice`: same assertions on `status_html(make_snapshot())` and on a populated one (`latest_date=DAY`), minus the map-position check (instead assert it appears before the `<h2>Last daily run</h2>` heading).
   - `test_emergency_notice_same_on_both_pages`: extract the `<p id="emergency-wa-notice" ...>...</p>` element from each page with a regex and assert they are equal strings (same notice and link).
   Add `tests/test_emergency_wa_walkthrough.py` modelled on `tests/test_site_walkthrough.py`: reads `docs/walkthroughs/60-emergency-wa-notice.md`; asserts it starts with `# 60 Emergency WA notice\n`, has no em dash, no 12-digit number, no dotted-quad IP, and its H2 lines equal exactly `## What changed`, `## Why`, `## How to check`, `## Likely questions`.
   Run `uv run pytest -q tests/test_publish.py -k "emergency or index_page or status" tests/test_emergency_wa_walkthrough.py` and confirm the new tests fail.
2. `src/fire_exposure/publish/render.py`: add module constants `EMERGENCY_WA_URL: Final = "https://www.emergency.wa.gov.au/"` and a function `emergency_notice_html() -> str` returning `<p class="emergency" id="emergency-wa-notice">These are satellite hotspots from NASA FIRMS, loaded once a day, so the newest data is about a day old. They are not fire warnings. For current incidents and warnings, see <a href="https://www.emergency.wa.gov.au/">Emergency WA</a>.</p>` (build the href from the constant). Pass `"EMERGENCY_NOTICE": emergency_notice_html()` in the value dicts of both `index_html` and `status_html`. Output stays deterministic and pure.
3. `src/fire_exposure/publish/templates/index.html`: in the header, put `__EMERGENCY_NOTICE__` after `__NOTICE__` and before the existing muted line (muted line unchanged). Add CSS `.emergency { margin: 8px 0; padding: 8px 12px; border: 1px solid var(--fg); border-left-width: 4px; border-radius: 4px; font-size: 1rem; color: var(--fg); }` using the existing variables so light and dark both work; not the `.muted` class.
4. `src/fire_exposure/publish/templates/status.html`: put `__EMERGENCY_NOTICE__` directly after the `<h1>Pipeline status</h1>` line, and add the same `.emergency` CSS rule to its `<style>` block (it has `--fg`, `--bg`, `--muted`, `--line` already). Note the status page `a { color: inherit }` rule is fine; add `text-decoration: underline` is default, leave it.
5. Create `docs/walkthroughs/60-emergency-wa-notice.md`: title `# 60 Emergency WA notice`, then H2 sections in order What changed (files touched: render.py, both templates, new tests, this note; no ship or live-site action, the live site picks it up on a later ship and site run), Why (hotspots come only from satellite passes, can be hidden by cloud or smoke, include stubble, prescribed and industrial burns, drop low-confidence detections, are loaded once a day at 02:17Z as whole UTC days so the newest data is about a day old; Emergency WA shows live DFES incidents; the muted line was kept because it states the same thing and the existing test checks it; a plain link needs no CloudFront or CSP change), How to check (`uv run pytest -q tests/test_publish.py tests/test_emergency_wa_walkthrough.py`, `uv run ruff check && uv run ruff format --check && uv run mypy`, `scripts/scan-identity` expected no output, and a render-by-hand snippet or the status of the tests), Likely questions (why not a warnings feed; why above the map; why the link has no target blank; does the CSV or GeoJSON change - no). Plain wording, no em dashes, no IPs, home paths, emails or 12-digit numbers.
6. Green: rerun the new tests, then the full gates `uv run pytest -q` (Colima and test DB are running on lux) and `uv run ruff check && uv run ruff format --check && uv run mypy`, then `scripts/scan-identity` (must print nothing). Fix any ruff-format drift with `uv run ruff format`.

## What each test proves
- index notice test: both the data page and the no-data page carry the exact link, the specified wording, an unmuted class, and sit before the controls and map.
- status notice test: the status page carries the same notice and link before its first section.
- same-on-both test: one shared source of truth, no wording drift.
- walkthrough test: file exists with the four H2 headings in order and is identity-safe.
- existing `test_index_page_strings` (unchanged) proves the muted line is still present and nothing existing regressed.

## Implementation Notes

- 2026-12-07T03:57:07.774Z: Lease: still working (heartbeat 1).
- 2026-12-07T04:17:29.370Z: Build done: 1271 passed, 1 skipped, 3 deselected; ruff, format and mypy clean. Committed on story/st-550e. Identity scan shows only the pre-existing st-bd54 board line 37, already scrubbed in the main checkout and landing with this story's board update. Live site picks the notice up on the next ship and site run (with st-6e43).
