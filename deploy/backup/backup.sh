#!/usr/bin/env bash
# Nightly pg_dump of the fire-exposure database on luminosity.
#
# Writes $FIRE_EXPOSURE_BACKUP_DIR/YYYY-MM-DD.dump (custom format, schemas meta,
# core and mart) plus a YYYY-MM-DD.counts sidecar of exact row counts when no
# writes landed during the dump, then prunes old dumps (prune.py).
#
# Env overrides:
#   FIRE_EXPOSURE_BACKUP_DIR   default /mnt/data/fire-exposure/curated/pgdump
#   FIRE_EXPOSURE_BACKUP_DATE  default today's local date (date +%F)
set -euo pipefail

here="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=lib.sh
. "$here/lib.sh"
dir="${FIRE_EXPOSURE_BACKUP_DIR:-/mnt/data/fire-exposure/curated/pgdump}"
day="${FIRE_EXPOSURE_BACKUP_DATE:-$(date +%F)}"
tmp="$dir/$day.dump.tmp"
final="$dir/$day.dump"
sidecar="$dir/$day.counts"


row_counts() {
    pg psql -U postgres -d exposure -At -F ' ' -v ON_ERROR_STOP=1 -f - \
        < "$here/row-counts.sql" | LC_ALL=C sort
}

mkdir -p "$dir"
trap 'rm -f "$tmp"' EXIT

before="$(row_counts)"
pg pg_dump -Fc -n meta -n core -n mart -U postgres exposure > "$tmp"
after="$(row_counts)"

if [ ! -s "$tmp" ]; then
    echo "backup: dump is empty" >&2
    exit 1
fi
pg pg_restore -l < "$tmp" > /dev/null

tables="$(printf '%s\n' "$after" | grep -c . || true)"
if [ "$tables" -eq 0 ]; then
    echo "backup: no tables found in meta, core or mart" >&2
    exit 1
fi

mv -f "$tmp" "$final"

if [ "$before" = "$after" ]; then
    printf '%s\n' "$after" > "$sidecar"
else
    rm -f "$sidecar"
    echo "backup: row counts changed during the dump (writes in flight); counts sidecar omitted"
fi

python3 "$here/prune.py" "$dir"

size="$(wc -c < "$final" | tr -d ' ')"
echo "backup: $day.dump, $size bytes, $tables tables"
