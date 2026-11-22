#!/usr/bin/env bash
# Restore a pg_dump into a scratch database and compare exact row counts.
#
# Usage: restore-test.sh [--live] [--notify] [DUMP_FILE]
#   DUMP_FILE  default: the newest *.dump in $FIRE_EXPOSURE_BACKUP_DIR
#              (default /mnt/data/fire-exposure/curated/pgdump)
#   --live     compare against live counts from the exposure database instead of
#              the dump's .counts sidecar (also the fallback when there is none)
#   --notify   post the summary line through discord-post.sh, pass or fail
#
# The dump holds meta, core and mart only. Mart foreign keys and views refer to
# ref.building_version and ref.building, so pg_restore prints errors for them.
# Error blocks that mention ref are tolerated and reported; any other error
# fails the run. The scratch database is always dropped on exit.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
dir="${FIRE_EXPOSURE_BACKUP_DIR:-/mnt/data/fire-exposure/curated/pgdump}"
scratch=exposure_restore_test

live=0
notify=0
dump=""
for arg in "$@"; do
    case "$arg" in
        --live) live=1 ;;
        --notify) notify=1 ;;
        -*) echo "restore-test: unknown option $arg" >&2; exit 2 ;;
        *) dump="$arg" ;;
    esac
done

admin() { pg psql -U postgres -d postgres -v ON_ERROR_STOP=1 -c "$1" < /dev/null; }
drop_scratch() { admin "DROP DATABASE IF EXISTS $scratch WITH (FORCE)"; }
row_counts() {
    pg psql -U postgres -d "$1" -At -F ' ' -v ON_ERROR_STOP=1 -f - \
        < "$here/row-counts.sql" | LC_ALL=C sort
}

summary=""
errfile="$(mktemp "${TMPDIR:-/tmp}/restore-test.XXXXXX")"
touched=0

# shellcheck disable=SC2329  # runs via the EXIT trap
finish() {
    local rc=$?
    trap - EXIT
    rm -f "$errfile"
    if [ "$touched" -eq 1 ]; then
        drop_scratch > /dev/null || echo "restore-test: could not drop $scratch" >&2
    fi
    if [ -z "$summary" ]; then
        summary="restore-test: FAIL dump=${dump:-none}: stopped early with status $rc"
        [ "$rc" -ne 0 ] && echo "$summary"
    fi
    if [ "$notify" -eq 1 ]; then
        "$here/discord-post.sh" "$summary" || echo "restore-test: Discord post failed" >&2
    fi
    exit "$rc"
}
trap finish EXIT

if [ -z "$dump" ]; then
    # Names sort by date. Prefer the newest dump that has a counts sidecar: the
    # backup omits it when the pipeline wrote during the dump, and live counts
    # are then a poor yardstick for a dump taken earlier. --live, or no dump
    # with a sidecar at all, takes the newest dump and compares against live.
    newest=""
    newest_with_sidecar=""
    for candidate in "$dir"/*.dump; do
        [ -e "$candidate" ] || continue
        newest="$candidate"
        [ -f "${candidate%.dump}.counts" ] && newest_with_sidecar="$candidate"
    done
    if [ -z "$newest" ]; then
        echo "restore-test: no *.dump files in $dir" >&2
        exit 1
    fi
    dump="$newest"
    if [ "$live" -eq 0 ] && [ -n "$newest_with_sidecar" ] && [ "$newest_with_sidecar" != "$newest" ]; then
        echo "restore-test: $(basename "$newest") has no counts sidecar; using $(basename "$newest_with_sidecar")"
        dump="$newest_with_sidecar"
    fi
fi
if [ ! -s "$dump" ]; then
    echo "restore-test: $dump is missing or empty" >&2
    exit 1
fi
dump_name="$(basename "$dump")"

# Expected counts: the sidecar when present (and not --live), else live.
basis=live
sidecar=""
case "$dump" in *.dump) sidecar="${dump%.dump}.counts" ;; esac
if [ "$live" -eq 0 ] && [ -n "$sidecar" ] && [ -f "$sidecar" ]; then
    basis=sidecar
    expected="$(LC_ALL=C sort "$sidecar")"
else
    expected="$(row_counts exposure)"
fi
echo "restore-test: dump $dump_name, expected counts basis $basis"

touched=1
drop_scratch
admin "CREATE DATABASE $scratch"
pg psql -U postgres -d "$scratch" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION postgis" < /dev/null

restore_rc=0
pg pg_restore --no-owner --no-privileges -U postgres -d "$scratch" \
    < "$dump" 2> "$errfile" || restore_rc=$?

# One line per error block: T (mentions ref, tolerated) or F, a tab, the block.
blocks="$(awk '
    function flush() {
        if (blk != "") {
            print ((blk ~ /(^|[^A-Za-z0-9_])ref([^A-Za-z0-9_]|$)/) ? "T" : "F") "\t" blk
            blk = ""
        }
    }
    /^pg_restore: / {
        flush()
        if ($0 ~ /errors ignored on restore/) next
        if ($0 ~ /Error while PROCESSING TOC/) next
        if ($0 ~ /[Ee]rror/) blk = $0
        next
    }
    { if (blk != "") blk = blk " | " $0 }
    END { flush() }
' "$errfile")"
tolerated="$(printf '%s\n' "$blocks" | grep -c '^T' || true)"
fatal="$(printf '%s\n' "$blocks" | grep -c '^F' || true)"

reasons=""
echo "restore-test: $tolerated tolerated pg_restore errors mentioning ref"
# Capture each pipeline and print it from the main shell: output written by
# short-lived children (grep, sed, head) reaches the journal without the user
# unit's fields, so `journalctl --user -u` would not show it.
detail="$(printf '%s\n' "$blocks" | grep '^T' | head -n 5 | cut -f2- | cut -c1-200 | sed 's/^/  /' || true)"
[ -n "$detail" ] && printf '%s\n' "$detail"
if [ "$fatal" -gt 0 ]; then
    echo "restore-test: $fatal pg_restore errors not mentioning ref"
    detail="$(printf '%s\n' "$blocks" | grep '^F' | head -n 10 | cut -f2- | cut -c1-300 | sed 's/^/  /' || true)"
    [ -n "$detail" ] && printf '%s\n' "$detail"
    reasons="$reasons $fatal non-ref restore errors;"
elif [ "$restore_rc" -ne 0 ] && [ "$tolerated" -eq 0 ]; then
    echo "restore-test: pg_restore exited $restore_rc with no recognised error text"
    detail="$(head -n 10 "$errfile" | cut -c1-300 || true)"
    [ -n "$detail" ] && printf '%s\n' "$detail"
    reasons="$reasons pg_restore exited $restore_rc;"
fi

restored="$(row_counts "$scratch")"

# name expected restored status, one line per table in either list
table="$(
    {
        printf '%s\n' "$expected" | sed 's/^/E /'
        printf '%s\n' "$restored" | sed 's/^/R /'
    } | awk '
        NF == 3 && $1 == "E" { want[$2] = $3; seen[$2] = 1 }
        NF == 3 && $1 == "R" { got[$2] = $3; seen[$2] = 1 }
        END {
            for (n in seen) {
                e = (n in want) ? want[n] : "-"
                g = (n in got) ? got[n] : "-"
                print n, e, g, (e == g) ? "OK" : "DIFF"
            }
        }' | LC_ALL=C sort
)"
tables="$(printf '%s\n' "$table" | grep -c . || true)"
diffs="$(printf '%s\n' "$table" | grep -c ' DIFF$' || true)"

echo "table expected restored"
printf '%s\n' "$table"
[ "$diffs" -gt 0 ] && reasons="$reasons $diffs tables differ;"
[ "$tables" -eq 0 ] && reasons="$reasons 0 tables compared;"

if [ -z "$reasons" ]; then
    summary="restore-test: PASS dump $dump_name, basis $basis, $tables tables"
    echo "$summary"
    exit 0
fi
summary="restore-test: FAIL dump $dump_name, basis $basis, $tables tables:${reasons%;}"
echo "$summary"
exit 1
