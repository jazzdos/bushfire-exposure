#!/usr/bin/env bash
# Restore a pg_dump into a scratch database and compare exact row counts.
#
# Usage: restore-test.sh [--live] [--notify] [--prep-sql FILE] [DUMP_FILE]
#   DUMP_FILE  default: the newest *.dump in $FIRE_EXPOSURE_BACKUP_DIR
#              (default /mnt/data/fire-exposure/curated/pgdump)
#   --live     compare against live counts from the exposure database instead of
#              the dump's .counts sidecar (also the fallback when there is none)
#   --notify   post the summary line through discord-post.sh, pass or fail
#   --prep-sql FILE
#              run FILE (psql, ON_ERROR_STOP) in the scratch database after
#              CREATE EXTENSION postgis and before pg_restore. For rehearsing a
#              restore into a database that already has ref. The scratch
#              database is still dropped on exit.
#
# Environment: FIRE_EXPOSURE_RESTORE_SOURCE_DB (default exposure) is the database
# whose live counts and object inventory are the yardstick;
# FIRE_EXPOSURE_RESTORE_SCRATCH (default exposure_restore_test) is the scratch
# database to create and drop.
#
# The dump holds meta, core and mart only. Mart foreign keys and views refer to
# ref.building_version and ref.building, so pg_restore prints errors for them.
# Error blocks that mention ref are tolerated and reported; any other error
# fails the run. The scratch database is always dropped on exit.
#
# Inventory check: inventory.sql lists the constraints, views and sequences in
# meta, core and mart. Each object in the source inventory that is absent from
# the restored one is reported as missing and fails the run. The exception is
# an object that depends on ref (a foreign key to a ref table, or a view that
# reads ref) when the scratch database has no ref schema, which is the ordinary
# nightly case: it is reported as tolerated. With a ref schema present (see
# --prep-sql) such an object that fails to restore is missing, because a ref
# error then means the ref data is wrong, not that ref is absent.
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
dir="${FIRE_EXPOSURE_BACKUP_DIR:-/mnt/data/fire-exposure/curated/pgdump}"
source_db="${FIRE_EXPOSURE_RESTORE_SOURCE_DB:-exposure}"
scratch="${FIRE_EXPOSURE_RESTORE_SCRATCH:-exposure_restore_test}"

live=0
notify=0
dump=""
prep_sql=""
while [ "$#" -gt 0 ]; do
    case "$1" in
        --live) live=1 ;;
        --notify) notify=1 ;;
        --prep-sql)
            if [ "$#" -lt 2 ]; then
                echo "restore-test: --prep-sql needs a file" >&2
                exit 2
            fi
            prep_sql="$2"
            shift
            ;;
        -*) echo "restore-test: unknown option $1" >&2; exit 2 ;;
        *) dump="$1" ;;
    esac
    shift
done
if [ -n "$prep_sql" ] && { [ ! -f "$prep_sql" ] || [ ! -r "$prep_sql" ]; }; then
    echo "restore-test: --prep-sql needs an existing file: $prep_sql" >&2
    exit 2
fi

admin() { pg psql -U postgres -d postgres -v ON_ERROR_STOP=1 -c "$1" < /dev/null; }
drop_scratch() { admin "DROP DATABASE IF EXISTS $scratch WITH (FORCE)"; }
row_counts() {
    pg psql -U postgres -d "$1" -At -F ' ' -v ON_ERROR_STOP=1 -f - \
        < "$here/row-counts.sql" | LC_ALL=C sort
}
inventory() { pg psql -U postgres -d "$1" -At -F ' ' -v ON_ERROR_STOP=1 -f - < "$here/inventory.sql" | LC_ALL=C sort; }

summary=""
errfile="$(mktemp "${TMPDIR:-/tmp}/restore-test.XXXXXX")"
touched=0

# shellcheck disable=SC2317,SC2329  # runs via the EXIT trap (SC2317 on shellcheck 0.9, SC2329 on 0.11)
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
    expected="$(row_counts "$source_db")"
fi
echo "restore-test: dump $dump_name, expected counts basis $basis"

touched=1
drop_scratch
admin "CREATE DATABASE $scratch"
pg psql -U postgres -d "$scratch" -v ON_ERROR_STOP=1 -c "CREATE EXTENSION postgis" < /dev/null
if [ -n "$prep_sql" ]; then
    pg psql -U postgres -d "$scratch" -v ON_ERROR_STOP=1 -f - < "$prep_sql"
fi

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

# Inventory: every constraint, view and sequence in the source must be in the
# restored database. Lines are "kind name dep"; match on kind and name only.
source_inventory="$(inventory "$source_db")"
restored_inventory="$(inventory "$scratch")"
ref_present="$(pg psql -U postgres -d "$scratch" -Atc \
    "SELECT count(*) FROM pg_namespace WHERE nspname = 'ref'" < /dev/null)"
inventory_diff="$(
    {
        printf '%s\n' "$source_inventory" | sed 's/^/E /'
        printf '%s\n' "$restored_inventory" | sed 's/^/R /'
    } | awk -v ref_present="$ref_present" '
        NF == 4 && $1 == "E" {
            key = $2 " " $3
            want[key] = 1
            dep[key] = $4
            order[++n] = key
        }
        NF == 4 && $1 == "R" { got[$2 " " $3] = 1 }
        END {
            for (i = 1; i <= n; i++) {
                key = order[i]
                if (key in got) continue
                tol = (ref_present == 0 && dep[key] == "ref")
                print (tol ? "tolerated " : "missing ") key
            }
        }' | LC_ALL=C sort
)"
inventory_total="$(printf '%s\n' "$source_inventory" | grep -c . || true)"
inventory_missing="$(printf '%s\n' "$inventory_diff" | grep -c '^missing ' || true)"
inventory_tolerated="$(printf '%s\n' "$inventory_diff" | grep -c '^tolerated ' || true)"
echo "restore-test: inventory $inventory_total objects in source, $inventory_missing missing, $inventory_tolerated tolerated (depend on ref)"
detail="$(printf '%s\n' "$inventory_diff" | grep '^missing ' | head -n 20 | sed 's/^/  /' || true)"
[ -n "$detail" ] && printf '%s\n' "$detail"
detail="$(printf '%s\n' "$inventory_diff" | grep '^tolerated ' | head -n 10 | sed 's/^/  /' || true)"
[ -n "$detail" ] && printf '%s\n' "$detail"
[ "$inventory_missing" -gt 0 ] && reasons="$reasons $inventory_missing objects missing from the restored database;"
[ "$inventory_total" -eq 0 ] && reasons="$reasons 0 objects in the source inventory;"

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
