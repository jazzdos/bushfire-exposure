# Shared helpers for backup.sh and restore-test.sh. Sourced, not run.
#
# pg runs a command inside the running postgis container of the fire-exposure
# compose project, stdin passed through. It finds the container by its compose
# labels, so it needs no compose file, no FIRE_EXPOSURE_* variables and no
# working directory, which is what a systemd timer has. Verified on luminosity
# with `env -i` and a cwd of /.

pg() {
    local cid
    cid="$(docker ps -q \
        --filter label=com.docker.compose.project=fire-exposure \
        --filter label=com.docker.compose.service=postgis)"
    if [ -z "$cid" ] || [ "$(printf '%s\n' "$cid" | grep -c .)" -ne 1 ]; then
        echo "pg: expected exactly one running postgis container for project fire-exposure" >&2
        return 1
    fi
    docker exec -i "$cid" "$@"
}
