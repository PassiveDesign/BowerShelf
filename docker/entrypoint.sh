#!/bin/sh
# Run the server as BOWERSHELF_PUID:BOWERSHELF_PGID, never as root.
set -eu

PUID="${BOWERSHELF_PUID:-1000}"
PGID="${BOWERSHELF_PGID:-1000}"

for pair in "BOWERSHELF_PUID=$PUID" "BOWERSHELF_PGID=$PGID"; do
    name="${pair%%=*}"
    value="${pair#*=}"
    case "$value" in
        *[!0-9]*) echo "$name must be a number other than 0" >&2; exit 2 ;;
    esac
    if [ "$value" -eq 0 ]; then
        echo "$name must be a number other than 0" >&2
        exit 2
    fi
done

export TZ="${BOWERSHELF_TZ:-UTC}"

if [ "$(id -u)" -eq 0 ]; then
    mkdir -p /config
    if [ "$(stat -c '%u:%g' /config)" != "$PUID:$PGID" ]; then
        chown -R "$PUID:$PGID" /config
    fi
    exec su-exec "$PUID:$PGID" python -m bowershelf
fi

exec python -m bowershelf
