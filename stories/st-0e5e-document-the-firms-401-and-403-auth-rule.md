---
id: st-0e5e
title: Document the FIRMS 401 and 403 auth rule in walkthrough 09
type: chore
priority: P3
depends_on: [st-1390]
discovered_from: st-1390
touches: [docs/walkthroughs/09-firms-client.md]
exclusive: false
created: 2026-11-20
updated: 2026-11-20
---

## Description

st-1390 made the FIRMS client raise FirmsAuthError for any HTTP 401 or 403 whose body matches no known text, after text classification and the 429 rule. docs/walkthroughs/09-firms-client.md still says errors are classified by body text alone (the paragraph on how FIRMS reports errors) and that an unexpected 4xx propagates as FetchError (the 'Why does an unclassified FetchError propagate?' answer), which now understates the rule. The walkthrough was outside st-1390's touches.

## Acceptance Criteria

- [ ] docs/walkthroughs/09-firms-client.md states that an HTTP 401 or 403 is FirmsAuthError whatever its body
- [ ] after text classification and the 429 rule
- [ ] and that other unclassified 4xx responses still propagate as FetchError
- [ ] The walkthrough keeps exactly the four H2 headings and contains no em dashes
- [ ] scripts/scan-identity exits 0

## Implementation Plan

1. Verified against the worktree (main 8ff8146): `src/fire_exposure/sources/firms.py` `_get_text`, inside `except FetchError`, first classifies the redacted `body_head` text via `_classify_text`, then raises `FirmsRateLimited` for status 429, then raises `FirmsAuthError` (key masked) for status 401 or 403, else re-raises the original `FetchError`. The st-1390 prerequisite is merged. No code or test change is needed.
2. Edit `docs/walkthroughs/09-firms-client.md` only, three spots:
   a. `## Why`, paragraph "FIRMS reports errors in two ways": keep the two-ways sentence, then say the client classifies by body text first, then applies the status rules: HTTP 429 is `FirmsRateLimited`, and an HTTP 401 or 403 is `FirmsAuthError` whatever its body, including an empty or unrecognised one. Keep the sentence about the CSV header and the `FirmsResponseError` for a 200 body that is neither.
   b. `## Likely questions`, answer under `### Why does an unclassified FetchError propagate?`: reword so the 401 or 403 case is not listed as propagating. State the rule order (text, then 429, then 401 or 403), and that other unclassified 4xx responses (for example 404), a 500 after the retries and a timeout still propagate as `FetchError` with the redacted message and status.
   c. `## What changed`, Errors bullet: change "Anything unclassified stays a `FetchError`." to mention that any 401 or 403 is `FirmsAuthError` and any other unclassified failure stays a `FetchError`.
3. Leave the rate-limit answer, the other bullets and the four H2 headings unchanged. No em dashes, flat factual prose, relative paths only.
4. Checks (the tests of this docs-only change): `grep -c '^## ' docs/walkthroughs/09-firms-client.md` prints 4 and the headings are exactly What changed, Why, How to check, Likely questions; `grep -c '—' docs/walkthroughs/09-firms-client.md` prints 0; `grep -n '401\|403' docs/walkthroughs/09-firms-client.md` shows the rule stated; `scripts/scan-identity` exits 0; `git diff --stat` shows only that one file. Optionally `uv run pytest -q tests/test_firms_client.py` still passes (no code touched).

## Implementation Notes

- 2026-11-20T07:42:23.435Z: build-flow run wf_4fedd5a4-39e done: three edits to walkthrough 09 (Why paragraph, Errors bullet, the unclassified FetchError answer). 4 H2 headings, no em dashes, scan-identity and scan-history exit 0; 215 passed, ruff and mypy clean (no code touched).

## Questions
