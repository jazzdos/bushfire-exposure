#!/usr/bin/env bash
# Install the backup, restore-test, logrotate and off-site sync machinery on
# luminosity.
#
# Run as the login user from any checkout or release that contains deploy/.
# Scripts are copied to stable paths under ~/.local/lib/fire-exposure/backup so
# the timers do not depend on the current release symlink. Safe to rerun. It
# never touches fire-exposure.service or the compose stack.
set -euo pipefail

deploy="$(cd "$(dirname "$0")/.." && pwd)"
lib="$HOME/.local/lib/fire-exposure/backup"
units="$HOME/.config/systemd/user"
conf="$HOME/.config/fire-exposure"
state="$HOME/.local/state/fire-exposure"
logs="$HOME/logs/fire-exposure"

mkdir -p "$lib" "$units" "$conf" "$state" "$logs"

for f in backup.sh restore-test.sh discord-post.sh prune.py; do
    install -m 0755 "$deploy/backup/$f" "$lib/$f"
done
install -m 0644 "$deploy/backup/lib.sh" "$lib/lib.sh"
install -m 0644 "$deploy/backup/row-counts.sql" "$lib/row-counts.sql"
install -m 0644 "$deploy/backup/inventory.sql" "$lib/inventory.sql"

sed "s|@LOG_DIR@|$logs|g" "$deploy/logrotate/fire-exposure.conf" > "$conf/logrotate.conf"

for u in \
    fire-exposure-backup.service fire-exposure-backup.timer \
    fire-exposure-restore-test.service fire-exposure-restore-test.timer \
    fire-exposure-logrotate.service fire-exposure-logrotate.timer \
    fire-exposure-offsite.service fire-exposure-offsite.timer; do
    install -m 0644 "$deploy/systemd/$u" "$units/$u"
done

systemctl --user daemon-reload
systemctl --user enable --now \
    fire-exposure-backup.timer \
    fire-exposure-restore-test.timer \
    fire-exposure-logrotate.timer \
    fire-exposure-offsite.timer
echo "install: scripts in $lib, units in $units, timers enabled"
