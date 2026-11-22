# 43 FIRMS body with no trailing newline

## What changed

- `src/fire_exposure/sources/firms.py`: `fetch_source_day` no longer rejects every body that does not end with a newline. The `endswith` check is replaced by a last-row completeness check, `_check_last_row_whole`, which runs only when the body has no trailing newline. The last line must have the same field count as the header and a non-empty last field, otherwise `FirmsTruncatedError` is raised with the cause. The check runs before `parse_hotspots`. The parsed-rows-equal-data-lines check and the landed bytes are unchanged, and no newline is added to the body.
- `tests/test_firms_client.py`: `test_fetch_day_no_trailing_newline_is_truncation` is replaced by `test_fetch_day_no_trailing_newline_complete_last_row_is_accepted`. New tests cover a body whose last field is removed (rejected, message names the last row) and a header-only body with no trailing newline (accepted with no rows). The mid-line cut, blank-line and newline-terminated header-only tests are unchanged.
- `tests/test_firms_parse.py`: a test that `parse_hotspots` returns the same rows with the final newline stripped.
- `tests/test_cli_hotspots.py`: a db-marked test that a body without a trailing newline lands byte for byte, loads 20 hotspots and still has 20 after `load`.
- `tests/fixtures/firms/README.md`: one sentence noting that live bodies have no trailing newline.
- `docs/plans/2026-11-20-bushfire-exposure-design.md`: the section 7 fetch-errors bullet that said a body without a trailing newline is rejected as truncated is reworded. Parsed rows must still equal data lines, and a body with no trailing newline is accepted only when its last row has the header's field count and a non-empty last field.
- The loader needed no change. `parse_hotspots` uses `splitlines`, and landing writes the received bytes unchanged.

## Why

- The first Dagster backfill of `daily_assets` on luminosity, backfill `vxlphykv`, failed all 5 runs at `firms_raw` with `FirmsTruncatedError` and the message that the body does not end with a newline.
- The live bodies were 127567 and 154913 characters long. Neither had a trailing newline, and both had a complete last row. The FIRMS area CSV endpoint does not send one.
- Every fixture in `tests/fixtures/firms/` ends with a newline, so the suite never saw a real body shape.
- st-83f8 reruns the backfill after this merges.

## How to check

- `uv run pytest -q tests/test_firms_client.py tests/test_firms_parse.py`
- `uv run pytest -q tests/test_cli_hotspots.py -k trailing_newline` (needs Colima running and `scripts/db-up`)
- `uv run pytest -q`
- `uv run ruff check && uv run ruff format --check && uv run mypy`

## Likely questions

- Does a cut exactly on a row boundary get caught? No. It is indistinguishable by content from a shorter complete body. That was already true before this change, and the client has no Content-Length or length guard, so no new check was invented.
- Why is the empty-last-field rule only applied without a trailing newline? A newline-terminated row is known to be complete, so the existing behaviour for those bodies is unchanged.
- Does the loader need to change? No. The db test shows a landed body without a trailing newline loads and reloads to the same 20 rows.
