# 57 Scan-identity allowlist for harmless home-path forms

## What changed

- `scripts/scan-identity`, grep pattern: the home-directory alternative now captures the segment after the prefix, the same way the Users alternative already did. Before, it matched only the prefix, so the filters could not tell a bare prefix from a full path.
- `scripts/scan-identity`, drop filters: the old `/Users/` and `<name>` clause is replaced by a separate filter. It drops a match that is a bare home prefix or bare Users prefix, or either prefix followed by a lower-case angle-bracket placeholder such as `<user>` or `<name>`, in each case optionally followed by full stops. A second clause in the same filter drops the container path, the home prefix followed by `app`, home prefix only, optionally followed by full stops. The noreply filter and the loopback and any-address filter are unchanged.
- `scripts/scan-identity`, header comment: lists the filters in plain words. The fail-closed behaviour (`set -euo pipefail`, the xargs 255 mapping, exit 2) is unchanged.
- `tests/test_scan_identity.py`: new tests that build each test line at runtime so the test file does not match the scan. Dropped classes: bare home prefix, bare Users prefix, either prefix with a lower-case placeholder, any of these with trailing full stops, and the container path under the home prefix. Kept (reported) classes: a real user name after either prefix, a name that starts with app plus a digit, plus more letters, or plus a dot suffix, an upper-case placeholder, a trailing address glued to the container path, and a line holding both a dropped form and a real path, which reports only the real one.
- `docs/walkthroughs/34-secret-scan.md`: the sentence on what `scan-identity` already drops now mentions the new filters and points here.

## Why

- The board files under `stories/` (st-445e, st-6527, st-a4a6) quote the container path from a dropped Dockerfile flag, the scan's own placeholder paths and the bare pattern. That made the scan print 12 lines on a clean checkout.
- The story CLI cannot rewrite notes on done stories, and `stories/` is CLI-only. Jarrod chose on 2026-12-04 to add a narrow exception (option b) rather than hand-edit the board files or skip `stories/` in the scan.
- The exception drops only the three forms above. Everything else is reported, including real user names, near misses such as app plus a digit, upper-case placeholders and an address glued to the container path.
- Trade-off accepted: any lower-case word in angle brackets counts as a placeholder, so a real name written inside angle brackets would pass. That is not a form a real path takes, so the risk is small.
- The two real home paths that were once in the st-845d and st-ae73 plans are already gone from the tracked files. They remain in git history, which the going-public story (M7) must decide on via `scripts/scan-history`.

## How to check

```
uv run pytest -q tests/test_scan_identity.py
```

Expected: all tests pass.

```
scripts/scan-identity; echo rc=$?
```

Run on a clean checkout of main after merge. Expected: no output, then `rc=0`.

Optional demonstration in a temporary repo. Build the path at runtime so no real-looking path is written into a tracked file:

```
d=$(mktemp -d) && cd "$d" && git init -q && p=/Users && printf '%s\n' "${p}/${USER}" > a.txt && git add a.txt && /path/to/scripts/scan-identity; echo rc=$?
```

Expected: one line naming `a.txt`, then `rc=1`. Replacing the file content with the bare prefix alone gives no output and `rc=0`.

## Likely questions

**Why not skip `stories/` in the scan?** The board files are tracked and become public with the repo. Skipping the directory would also hide a real path added to a future story. The narrow filters drop only forms that cannot identify anyone.

**Why is the container path allowed but not other names starting with app?** The container path is a fixed, known string that appears in the dropped Dockerfile flag. A name that starts with app but is longer, or has a digit or a dot suffix, could be a real user name, so it is reported. The filter matches `app` exactly, with only full stops after it.

**What about the placeholder loophole?** A lower-case word in angle brackets after either prefix passes, so a real name written that way would not be caught. Real paths do not contain angle brackets, so this is accepted. Upper-case placeholders are still reported.

**What happens to history?** The scan reads tracked files at the working tree only. The two real home paths once in the st-845d and st-ae73 plans are gone from the tree but remain in history. M7 decides what to do about them, using `scripts/scan-history`, before the repo goes public.

History mode now exists as `scripts/scan-identity --history`, so a home path that was added and later removed is found; see `docs/walkthroughs/64-history-home-paths.md`.
