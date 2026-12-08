# 34 Secret scan with gitleaks

## What changed

- Added `.pre-commit-config.yaml`. It defines one pre-commit hook, `gitleaks-system` from the gitleaks repo at `rev: v8.30.1`. The hook runs the `gitleaks` binary found on PATH over the staged changes at commit time. `pass_filenames: false` is set because the upstream entry takes no file arguments; without it pre-commit appends the staged filenames and gitleaks exits with `accepts at most 1 arg`.
- Added `.gitleaks.toml`. It extends the gitleaks default ruleset (`useDefault = true`) and adds three allowlists. Each is an exact, anchored value, with no path, commit or stopword exclusions:
  - the secret value `0123456789abcdef0123456789abcdef`, the dummy MAP_KEY in `tests/test_http.py`;
  - the secret value `FAKEKEY0123456789`, a dummy key in `tests/test_firms_client.py` on the unmerged branch `story/st-7f84`;
  - the two noreply address forms, `<digits>+<login>@users.noreply.github.com` and `noreply@anthropic.com`, matched against the whole match text.
- Added `scripts/scan-history`. It runs `gitleaks git` over all refs, including merge commit diffs (`--log-opts="--all --full-history -m"`), with `--redact`, then runs `scripts/scan-identity`. It exits 0 only when both are clean, 1 when either reports findings, and 2 when gitleaks is not on PATH. It prints one summary line per half. It writes no report file.
- Added `pre-commit` as a uv dev dependency (`pyproject.toml`, `uv.lock`) so `uv run pre-commit` works.

The hook is not installed in this repository by this change. Installing it is a human step, described under How to check.

## Why

The hook is `gitleaks-system` rather than `gitleaks` (the golang hook). The golang hook builds gitleaks from source and needs a Go toolchain, which lux does not have. `gitleaks-system` uses the binary already on PATH, so the hook and `scripts/scan-history` run the same binary against the same `.gitleaks.toml`. The trade-off is that the version is whatever is on PATH. The config pins `rev: v8.30.1` to document the intended version, so keep the installed binary at 8.30.x.

`scripts/scan-history` scans all refs, not only main, and it scans merge commit diffs. Plain `git log -p` emits no diff for merge commits, so a secret added only while resolving a merge conflict would be missed without `-m`. An unmerged branch becomes public history when it is merged, or when the repo is pushed with `--all`, so a secret on any branch has to be caught before the repo goes public. The cost is that dummy keys on those branches are reached too, which is why the allowlist holds exact values for them. `FAKEKEY0123456789` is precautionary: the default rules do not flag it today.

`scripts/scan-history` also runs `scripts/scan-identity`, the identity scan from STANDARDS section 5, so one command covers both checks. `scan-identity` already drops the two literals `127.0.0.1` and `0.0.0.0` that tracked story files hold. Since story st-6527 it also drops bare home and Users prefixes, lower-case angle-bracket placeholders and the container path under the home prefix (see walkthrough 57). It scans tracked files at the working tree, not history. The story board files make it fail on a dirty main checkout, so run `scripts/scan-history` on a clean checkout.

The gitleaks default ruleset has no email rule, so the noreply allowlist is defensive. It keeps the config valid if a rule that matches addresses is added later.

Rejected alternatives:

- A path allowlist for `tests/` or `stories/`. It would hide a real key committed under those paths. Exact values only exempt the one known dummy.
- A HEAD-only or main-only scan. It misses unmerged branches that later become public history.
- Omitting `--redact`. gitleaks would then print the matched secret into the terminal and into any captured log.

## How to check

Check the config parses:

```
uv run pre-commit validate-config .pre-commit-config.yaml
```

Expected: exit 0 and no output.

Run the history scan on a clean checkout:

```
scripts/scan-history; echo rc=$?
```

Expected: the gitleaks version line, `no leaks found`, then `scan-history: gitleaks clean`, `scan-history: scan-identity clean` and `rc=0`.

Show that the allowlist is what keeps the scan clean, by running with default rules only:

```
printf 'title = "default only"\n[extend]\nuseDefault = true\n' > "$TMPDIR/default-only.toml"
gitleaks dir --config "$TMPDIR/default-only.toml" --redact --no-banner --no-color .; echo rc=$?
```

Expected: `rc=1` with one finding, rule `generic-api-key`, in `tests/test_http.py`, with the secret shown as `REDACTED`.

### Throwaway clone proof

This proves the hook and the history scan on a scratch clone, with no change to the real repo. Run it from the story worktree. Nothing in it writes `.git/hooks` in the real repo.

```
wt=$(git rev-parse --show-toplevel)
tmp=$(mktemp -d)
git clone -q --no-hardlinks "$wt" "$tmp/clone"
export PRE_COMMIT_HOME="$tmp/pc-home"
cd "$tmp/clone"
git config user.name tester
git config user.email 0+tester@users.noreply.github.com
git config core.hooksPath          # must print nothing
cp "$wt/.pre-commit-config.yaml" "$wt/.gitleaks.toml" .
cp "$wt/scripts/scan-history" scripts/scan-history
git add .pre-commit-config.yaml .gitleaks.toml scripts/scan-history
git commit -q -m 'add scan config'    # hook not installed yet
"$wt/.venv/bin/pre-commit" install    # clone only
```

Expected: `pre-commit installed at .git/hooks/pre-commit`. Then, in the real repo, `ls "$(git -C "$wt" rev-parse --git-path hooks)"` shows no `pre-commit` file.

A clean commit passes:

```
echo hello > notes.txt
git add notes.txt
git commit -m clean
```

Expected: `Detect hardcoded secrets....Passed` and a new commit `clean`.

A fake AWS credential fails. The values are built at runtime from random characters, so no key text is written to any file in the repo:

```
akid="AKIA$(LC_ALL=C tr -dc 'A-Z2-7' </dev/urandom | head -c 16)"
secret="$(LC_ALL=C tr -dc 'A-Za-z0-9/+' </dev/urandom | head -c 40)"
printf 'aws_access_key_id = "%s"\naws_secret_access_key = "%s"\n' "$akid" "$secret" > creds.txt
git add creds.txt
git commit -m 'add creds' > "$tmp/s3.out" 2>&1; echo rc=$?
git log --oneline | head -1
grep -F -e "$akid" -e "$secret" "$tmp/s3.out"
```

Expected: `rc=1`, the log head is still `clean`, and the final grep prints nothing. The captured output, with colour codes and the banner removed, is:

```
Detect hardcoded secrets.................................................Failed
- hook id: gitleaks-system
- exit code: 1

Finding:     ...ws_access_key_id = "REDACTED
Secret:      REDACTED
RuleID:      aws-access-token
Entropy:     3.721928
File:        creds.txt
Line:        1
Fingerprint: creds.txt:aws-access-token:1

Finding:     aws_secret_access_key = "REDACTED"
Secret:      REDACTED
RuleID:      generic-api-key
Entropy:     4.565311
File:        creds.txt
Line:        2
Fingerprint: creds.txt:generic-api-key:2

WRN leaks found: 2
```

The entropy figures vary with the random values. The default rules catch both lines: `aws-access-token` for the key id and `generic-api-key` for the variable named `aws_secret_access_key`.

The history scan catches a commit that bypassed the hook:

```
git commit --no-verify -q -m 'add creds (bypass)'
scripts/scan-history > "$tmp/s4.out" 2>&1; echo rc=$?
grep -F -e "$akid" -e "$secret" "$tmp/s4.out"
git reset -q --hard HEAD~1
```

Expected: `rc=1`. The output lists the same two findings with `REDACTED` secrets, now carrying a `Commit:` line, followed by `scan-history: gitleaks FAILED` and `scan-history: scan-identity clean`. The grep prints nothing.

The identity half fails on a private address built at runtime:

```
printf '%s.%s.%s.%s\n' 10 1 2 3 > addr.txt
git add addr.txt
git commit --no-verify -q -m 'add addr'
scripts/scan-history; echo rc=$?
git reset -q --hard HEAD~1
```

Expected: `rc=1`. gitleaks reports `no leaks found`, scan-identity prints one line of the form `addr.txt:1:<address>`, and the summary reads `scan-history: gitleaks clean` then `scan-history: scan-identity FAILED`.

Clean up and confirm the real repo is untouched:

```
cd "$wt"
rm -rf "$tmp"
ls "$tmp"                                  # fails: no such file or directory
git status --short
ls "$(git rev-parse --git-path hooks)" | grep -c '^pre-commit$'    # 0
```

### Human step: enable the hook in the real repo

This was deliberately not run by the worker. Once, in the main checkout, Jarrod runs:

```
uv run pre-commit install
```

Hooks live in the shared git directory, so after this the hook runs on every commit in the main checkout and in every worktree, but only where `.pre-commit-config.yaml` exists in the checked-out branch. In-flight worktrees on branches older than this merge (for example st-7f84 and st-c012) do not have the file, and every commit there fails with `No .pre-commit-config.yaml file was found`. Merge main into those branches (or finish them) before or after running install, so the worker loop does not stall. Do not set `--allow-missing-config` to get past the error: it silently skips the scan on those branches. It needs `gitleaks` on PATH (`gitleaks version` should print 8.30.x). To bypass it for one commit, use `git commit --no-verify`, and then run `scripts/scan-history`.

Run `scripts/scan-history` again just before H6 (making the repo public), on a clean checkout.

## Likely questions

### Why not scan only main?

An unmerged branch becomes part of public history when it is merged or when the repo is pushed with `--all`. A key committed there and later removed is still in the history. Scanning all refs finds it before the repo goes public.

### Why allowlist exact values and not a path?

A path allowlist for `tests/` or `stories/` would also hide a real key pasted into a test file. An exact anchored value only exempts the one known dummy, so any other secret in the same file is still reported.

### Why is the fake key not in the repo?

The proof builds the fake AWS credential at runtime from random characters. A literal key in a tracked file would itself be a finding in every future scan, and would need an allowlist entry that weakens the config.

### Does the hook scan history?

No. The hook scans the staged diff only. `scripts/scan-history` covers committed history across all refs, including merge commit diffs.

### What if gitleaks flags a new dummy key?

First confirm it is a dummy. Then add its exact value to `.gitleaks.toml` as an anchored regex under `regexTarget = "secret"`, with a description saying where it lives. Never add a path.

### Why does scan-history exit 1 for scan-identity findings too?

The script is the single pre-public check, so it fails when either half fails. The summary lines say which half failed: `scan-history: gitleaks FAILED` or `scan-history: scan-identity FAILED`.

### What does `--redact` do?

It replaces the matched secret with `REDACTED` in gitleaks output, so a finding does not print the secret into the terminal, a CI log or a captured file. The fingerprint and file and line still identify the finding.

History mode for the identity scan now exists as `scripts/scan-identity --history`, which `scripts/scan-history` also runs; see `docs/walkthroughs/64-history-home-paths.md`.
