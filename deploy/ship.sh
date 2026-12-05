#!/usr/bin/env bash
# shellcheck disable=SC2016,SC2029  # $HOME and $(...) must expand on luminosity
# Ship one main commit to luminosity and restart the stack on it.
#
# Usage: deploy/ship.sh [--dry-run] <40-character commit sha>
#
# Steps, in order; any failure stops the script before the restart:
#   1. check that ~/.config/fire-exposure/host.env sets FIRE_EXPOSURE_PG_DATA
#      to an existing directory, before anything is built or stopped
#   2. check the data root (step H7) and create the Dagster and log directories
#   3. git archive the commit into ~/projects/fire-exposure/releases/<sha>
#   4. build fire-exposure:<sha> from that directory, on luminosity
#   5. run the migrations with the new image
#   6. point ~/projects/fire-exposure/current at the release
#   7. install the two systemd user units and reload
#   8. checkpoint the running PostGIS so the restart's stop is short
#   9. restart fire-exposure.service
# The migrations run before the switch, so the daemon never launches runs of
# new code against an old schema. --dry-run prints the commands and runs none.
set -euo pipefail

HOST=luminosity
DRY_RUN=0
SHA=""

usage() {
    echo "usage: deploy/ship.sh [--dry-run] <40-character commit sha>"
}

fail_usage() {
    echo "ship.sh: $1" >&2
    usage >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dry-run) DRY_RUN=1; shift ;;
        -h | --help) usage; exit 0 ;;
        -*) fail_usage "unknown option: $1" ;;
        *)
            [ -z "$SHA" ] || fail_usage "only one sha may be given"
            SHA=$1
            shift
            ;;
    esac
done

[ -n "$SHA" ] || fail_usage "a commit sha is required"
[[ $SHA =~ ^[0-9a-f]{40}$ ]] || fail_usage "the sha must be 40 lowercase hex characters: $SHA"

# Single-quoted parts are expanded by the remote shell on luminosity.
BASE='$HOME/projects/fire-exposure'
RELEASE="$BASE/releases/$SHA"
COMPOSE="docker compose -p fire-exposure -f deploy/compose.yaml"
TOKEN='"$(cat "$HOME/.config/credstore/op-service-account-token")"'
# Untracked, non-secret host config on luminosity: KEY=value lines with no
# quotes or spaces, which sh and systemd's EnvironmentFile= read alike.
# compose.yaml requires FIRE_EXPOSURE_PG_DATA, so every compose call loads it.
HOST_ENV='$HOME/.config/fire-exposure/host.env'
LOAD_HOST_ENV="unset FIRE_EXPOSURE_PG_DATA && set -a && . \"$HOST_ENV\" && set +a"

remote() {
    if [ "$DRY_RUN" -eq 1 ]; then
        printf "ssh %s '%s'\n" "$HOST" "$1"
    else
        ssh "$HOST" "$1"
    fi
}

if [ "$DRY_RUN" -eq 0 ]; then
    cd "$(dirname "$0")/.."
    git cat-file -e "$SHA^{commit}" 2>/dev/null || { echo "ship.sh: $SHA is not a commit in this repository" >&2; exit 1; }
    git merge-base --is-ancestor "$SHA" main || { echo "ship.sh: $SHA is not on main" >&2; exit 1; }
fi

# Step 1, on luminosity: fail before anything is built, migrated or stopped
# when the PostGIS data directory is not configured.
remote "test -f \"$HOST_ENV\" || { echo \"ship.sh: $HOST_ENV is missing; it must set FIRE_EXPOSURE_PG_DATA to the PostGIS data directory\" >&2; exit 1; }; $LOAD_HOST_ENV || exit 1; test -n \"\${FIRE_EXPOSURE_PG_DATA:-}\" || { echo \"ship.sh: FIRE_EXPOSURE_PG_DATA is not set in $HOST_ENV\" >&2; exit 1; }; test -d \"\$FIRE_EXPOSURE_PG_DATA\" || { echo \"ship.sh: FIRE_EXPOSURE_PG_DATA=\$FIRE_EXPOSURE_PG_DATA is not an existing directory\" >&2; exit 1; }"

remote 'test -d /mnt/data/fire-exposure && test -w /mnt/data/fire-exposure && mkdir -p /mnt/data/fire-exposure/dagster "$HOME/logs/fire-exposure" '"\"$RELEASE\""

EXTRACT="tar -x -C \"$RELEASE\""
if [ "$DRY_RUN" -eq 1 ]; then
    printf "git archive --format=tar %s | ssh %s '%s'\n" "$SHA" "$HOST" "$EXTRACT"
else
    git archive --format=tar "$SHA" | ssh "$HOST" "$EXTRACT"
fi

remote "cd \"$RELEASE\" && docker build -f deploy/Dockerfile -t fire-exposure:$SHA --build-arg FIRE_EXPOSURE_GIT_SHA=$SHA --build-arg FIRE_EXPOSURE_UV_LOCK_SHA256=\"\$(sha256sum uv.lock | cut -d \" \" -f 1)\" ."

# --no-deps: the migrate step must not recreate or restart PostGIS. It needs
# PostGIS already running.
remote "cd \"$RELEASE\" && export PATH=\"\$HOME/.local/bin:\$PATH\" FIRE_EXPOSURE_RELEASE=$SHA FIRE_EXPOSURE_UID=\"\$(id -u)\" FIRE_EXPOSURE_GID=\"\$(id -g)\" && $LOAD_HOST_ENV && OP_SERVICE_ACCOUNT_TOKEN=$TOKEN op run --env-file .env.tpl -- $COMPOSE run --rm -T --no-deps code fire-exposure migrate"

remote "cd \"$BASE\" && ln -sfn \"releases/$SHA\" current.new && mv -T current.new current"

remote "mkdir -p \"\$HOME/.config/systemd/user\" && install -m 0644 \"$RELEASE/deploy/systemd/fire-exposure.service\" \"$RELEASE/deploy/systemd/fire-exposure-alert@.service\" \"\$HOME/.config/systemd/user/\" && systemctl --user daemon-reload"

# The running PostGIS container still carries the old 10 s stop timeout. A
# CHECKPOINT now shortens the shutdown checkpoint, so the restart's stop does
# not overrun. A failure stops the ship (set -e) before the restart.
remote "cd \"$RELEASE\" && export PATH=\"\$HOME/.local/bin:\$PATH\" FIRE_EXPOSURE_RELEASE=$SHA FIRE_EXPOSURE_UID=\"\$(id -u)\" FIRE_EXPOSURE_GID=\"\$(id -g)\" && $LOAD_HOST_ENV && OP_SERVICE_ACCOUNT_TOKEN=$TOKEN op run --env-file .env.tpl -- $COMPOSE exec -T postgis psql -U postgres -c CHECKPOINT"

remote "systemctl --user restart fire-exposure.service"
