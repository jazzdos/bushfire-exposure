#!/usr/bin/env bash
# STANDARDS.md section 5 identity scan: the one place the pattern, the ignore filter and the excluded paths live.
# Usage (run inside the repo to scan):
#   identity-scan.sh --all                  every tracked file (the section 5 check)
#   identity-scan.sh --staged               lines added in the index (pre-commit)
#   identity-scan.sh --branch [<ref>]       lines added on HEAD since its merge base with <ref> (story gate)
#                                           default <ref>: baseBranch from .agents/shousper-stories/config.json
#                                           (this checkout, else the primary checkout) when set, otherwise main
#   identity-scan.sh --commit <rev>         lines added by one commit
#   identity-scan.sh --range <a>..<b>       each non-merge commit in the range, one by one (per-commit CI)
# Output is file:line:match per hit. Exit 0 = clean, 1 = hits, 2 = usage error or an internal stage failure (git, awk, grep).
# Scanning is byte-based, so invalid UTF-8 and NUL bytes in a file neither abort a stage nor hide a hit.
set -euo pipefail
# Byte semantics: non-UTF-8 text cannot abort awk or grep, and BSD and GNU tools behave the same.
export LC_ALL=C

# Trigger strings are built by concatenation so this file holds no literal home path.
hp='/ho''me/'
PATTERN="/Users/[A-Za-z0-9._<>-]*|${hp}|([0-9]{1,3}\\.){3}[0-9]{1,3}|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[a-z]{2,}"
IGNORE='users\.noreply\.github\.com$|:(/Users/(<name>)?|noreply@anthropic\.com)$'
EXCLUDES=(':!*.lock' ':!*.lockb' ':!*package-lock.json')

die() { echo "identity-scan: $*" >&2; exit 2; }
usage() { sed -n '3,/^# Output is/p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }

# $1 = file of file:line:match lines. Prints those not matching the ignored boilerplate.
# grep exit 1 (nothing left) is fine; anything above 1 is a failed stage, not a clean scan.
filter_file() {
  local rc=0
  grep -avE "$IGNORE" "$1" || rc=$?
  [ "$rc" -le 1 ] || die "grep failed"
}

# $@ = git arguments producing a unified diff. Prints file:line:match for every added line that matches PATTERN.
# One pass: awk lists the added lines, one grep matches all of them, one awk maps hits back to file:line.
# errexit is off inside the callers' $(...), so every stage status is checked explicitly.
scan_diff() {
  local diff_file clean_file meta body hits joined rc
  diff_file="$(mktemp "$TMPD/diff.XXXXXX")" || die "mktemp failed"
  clean_file="$(mktemp "$TMPD/clean.XXXXXX")" || die "mktemp failed"
  meta="$(mktemp "$TMPD/meta.XXXXXX")" || die "mktemp failed"
  body="$(mktemp "$TMPD/body.XXXXXX")" || die "mktemp failed"
  hits="$(mktemp "$TMPD/hits.XXXXXX")" || die "mktemp failed"
  joined="$(mktemp "$TMPD/joined.XXXXXX")" || die "mktemp failed"
  git -c core.quotepath=off "$@" --no-color --no-ext-diff --no-prefix -U0 -- . "${EXCLUDES[@]}" > "$diff_file" || die "git diff failed"
  # NUL bytes become \001 so no later stage drops or chokes on them; line numbering is unaffected.
  tr '\000' '\001' < "$diff_file" > "$clean_file" || die "tr failed"
  # Header and hunk state machine: meta gets "path:line" and body gets the text of each added line, in step.
  awk -v meta="$meta" -v body="$body" '
    /^diff / { inhdr = 1; f = ""; cnt = 0; next }
    inhdr && /^\+\+\+ / { f = substr($0, 5); sub(/\t.*$/, "", f); if (f == "/dev/null") f = ""; next }
    /^@@/ {
      inhdr = 0
      s = $3; sub(/^\+/, "", s)
      n = split(s, p, ","); ln = p[1] + 0; cnt = (n > 1) ? p[2] + 0 : 1
      next
    }
    !inhdr && /^\+/ && f != "" && cnt > 0 { print f ":" ln > meta; print substr($0, 2) > body; ln++; cnt-- }
    END { close(meta); close(body) }
  ' "$clean_file" || die "awk failed"
  if [ -s "$body" ]; then
    rc=0
    grep -anoE "$PATTERN" "$body" > "$hits" || rc=$?
    [ "$rc" -le 1 ] || die "grep failed"
    if [ -s "$hits" ]; then
      awk '
        NR == FNR { m[FNR] = $0; next }
        { i = index($0, ":"); print m[substr($0, 1, i - 1) + 0] ":" substr($0, i + 1) }
      ' "$meta" "$hits" > "$joined" || die "awk failed"
      filter_file "$joined"
    fi
  fi
  rm -f "$diff_file" "$clean_file" "$meta" "$body" "$hits" "$joined"
}

scan_commit() {
  local rev="$1"
  git rev-parse --verify -q "$rev^{commit}" >/dev/null || die "not a commit: $rev"
  local sha; sha="$(git rev-parse --short "$rev")"
  local out; out="$(scan_diff diff-tree -p -r --root --no-commit-id "$rev")" || exit $?
  if [ -n "$out" ]; then echo "identity-scan: commit $sha adds:" >&2; printf '%s\n' "$out"; fi
}

default_base() {
  local r
  for r in main master origin/main origin/master; do
    if git rev-parse --verify -q "$r^{commit}" >/dev/null; then echo "$r"; return; fi
  done
  die "no base branch found (tried main, master, origin/main, origin/master); pass one"
}

# Prints baseBranch from the story config: this checkout's file first, then the primary checkout's (a linked
# worktree's config may be untracked and live only there). Prints nothing when unset, empty, unreadable or malformed.
# python3 parses any JSON layout. The sed fallback reads one key per line (pretty-printed JSON); a minified
# single-line config needs python3.
config_base_branch() {
  local rel=.agents/shousper-stories/config.json top common f v
  top="$(pwd -P)"
  common="$(cd "$(git rev-parse --git-common-dir)" 2>/dev/null && pwd -P)" || common=""
  common="${common%/.git}"
  for f in "$top/$rel" ${common:+"$common/$rel"}; do
    [ -r "$f" ] || continue
    v=""
    if command -v python3 >/dev/null 2>&1 && v="$(python3 -I -c '
import json, sys
try:
    with open(sys.argv[1]) as fh:
        b = json.load(fh).get("baseBranch")
except Exception:
    b = None
if isinstance(b, str) and b:
    print(b)
' "$f" 2>/dev/null)"; then
      :
    else
      v="$(sed -n 's/^[[:space:]]*"baseBranch"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$f" 2>/dev/null | head -n 1)" || v=""
    fi
    if [ -n "$v" ]; then printf '%s\n' "$v"; return; fi
  done
}

mode="${1:-}"
[ -n "$mode" ] || usage
git rev-parse --show-toplevel >/dev/null 2>&1 || die "not inside a git repository"
cd "$(git rev-parse --show-toplevel)"
# Subshells from $(...) do not run this trap; a die there exits 2 and the parent's `|| exit $?` fires it.
TMPD="$(mktemp -d)" || die "mktemp failed"
trap 'rm -rf "$TMPD"' EXIT
out=""
case "$mode" in
  --all)
    list="$(mktemp "$TMPD/list.XXXXXX")" || die "mktemp failed"
    hits="$(mktemp "$TMPD/hits.XXXXXX")" || die "mktemp failed"
    # Symlinks (index mode 120000) are not scanned: grep cannot open a dangling one. Entries are NUL-separated
    # "mode sha stage<TAB>path"; NUL becomes \001 for awk and back afterwards, so the list stays NUL-safe.
    git ls-files -s -z -- . "${EXCLUDES[@]}" | tr '\000' '\001' \
      | awk 'BEGIN { RS = ORS = "\001" } substr($0, 1, 6) != "120000" { i = index($0, "\t"); print substr($0, i + 1) }' \
      | tr '\001' '\000' > "$list" || die "git ls-files failed"
    # grep exit 1 (no match in a batch) is fine; any other status fails the whole scan.
    xargs -0 -r sh -c 'grep -HnoEa -d skip -- "$0" "$@" || [ $? -eq 1 ]' "$PATTERN" < "$list" > "$hits" || die "grep failed"
    out="$(filter_file "$hits")" || exit $? ;;
  --staged)
    out="$(scan_diff diff --cached)" || exit $? ;;
  --branch)
    base="${2:-}"
    if [ -z "$base" ]; then
      base="$(config_base_branch)"
      if [ -n "$base" ]; then
        git rev-parse --verify -q "$base^{commit}" >/dev/null || die "baseBranch '$base' from config.json is not a commit"
      else
        base="$(default_base)" || exit $?
      fi
    fi
    mb="$(git merge-base "$base" HEAD)" || die "no merge base with $base"
    out="$(scan_diff diff "$mb" HEAD)" || exit $? ;;
  --commit)
    [ -n "${2:-}" ] || usage
    out="$(scan_commit "$2")" || exit $? ;;
  --range)
    [ -n "${2:-}" ] || usage
    revs="$(git rev-list --reverse --no-merges "$2")" || die "bad range: $2"
    for r in $revs; do
      c="$(scan_commit "$r")" || exit $?
      [ -z "$c" ] || out="${out:+$out$'\n'}$c"
    done ;;
  *) usage ;;
esac
[ -z "$out" ] && exit 0
printf '%s\n' "$out"
exit 1
