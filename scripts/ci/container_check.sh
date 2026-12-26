#!/usr/bin/env bash
# Start the image and check what only a real container can show.
# Usage: scripts/ci/container_check.sh <image>   (run from the repository root)
set -euo pipefail

image="${1:?usage: container_check.sh <image>}"
name="bowershelf-check-$$"
port=9000
base="http://127.0.0.1:$port"

pass() { echo "PASS $1"; }
fail() { echo "FAIL $1" >&2; exit 1; }

show_log() {
    docker logs "$name" 2>&1 | sed -E 's/(setup code: )[0-9a-f]+/\1****/' || true
}

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        echo "--- container log ---"
        show_log
    fi
    docker rm -f "$name" "$name-root" >/dev/null 2>&1 || true
    docker volume rm "$name" >/dev/null 2>&1 || true
    exit "$status"
}
trap cleanup EXIT

wait_healthy() {
    for _ in $(seq 1 60); do
        if [ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" = healthy ]; then
            return 0
        fi
        sleep 1
    done
    return 1
}

post() {
    curl --silent --output /dev/null --write-out '%{http_code}' --max-time 10 \
        -H 'Content-Type: application/json' -H 'X-BowerShelf-CSRF: 1' \
        --data-binary @- "$base$1"
}

docker volume create "$name" >/dev/null
docker run -d --name "$name" \
    -e BOWERSHELF_PUID=12345 -e BOWERSHELF_PGID=23456 -e BOWERSHELF_PORT=$port \
    -p "127.0.0.1:$port:$port" -v "$name:/config" "$image" >/dev/null
wait_healthy || fail "1 not healthy within 60 s"
pass "1 healthy"

version="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' server/bowershelf/__init__.py)"
reply="$(curl --silent --fail --max-time 10 "$base/api/health")"
[ -n "$version" ] && [ "$reply" = "{\"status\":\"ok\",\"version\":\"$version\"}" ] ||
    fail "2 health replied $reply"
pass "2 health returns version $version"

# 'docker exec id' would show the exec user, so read the server process itself.
ids="$(docker exec "$name" cat /proc/1/status | awk '/^(Uid|Gid):/ {print $1, $2, $3, $4, $5}')"
[ "$ids" = "$(printf 'Uid: 12345 12345 12345 12345\nGid: 23456 23456 23456 23456')" ] ||
    fail "3 server process runs as: $ids"
pass "3 server process runs as 12345:23456"

owner="$(docker exec "$name" stat -c '%u:%g' /config/bowershelf.db)"
[ "$owner" = "12345:23456" ] || fail "4 database belongs to $owner"
pass "4 database belongs to 12345:23456"

sqlite="$(docker exec "$name" python -c '
import sqlite3
from bowershelf.db import sqlite_has_wal_fix
assert sqlite_has_wal_fix(sqlite3.sqlite_version_info), sqlite3.sqlite_version
print(sqlite3.sqlite_version)
')" || fail "5 SQLite lacks the WAL fix"
pass "5 SQLite $sqlite has the WAL fix"

code="$(docker logs "$name" 2>&1 | sed -n 's/.*BowerShelf setup code: \([0-9a-f]\{16\}\).*/\1/p')"
[ -n "$code" ] || fail "6 no setup code in the log"
phrase="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
status="$(printf '{"code":"%s","username":"first","display_name":"First","password":"%s"}' \
    "$code" "$phrase" | post /api/v1/setup)"
[ "$status" = 201 ] || fail "6 setup answered $status"
docker restart "$name" >/dev/null
wait_healthy || fail "6 not healthy after a restart"
status="$(printf '{"username":"first","password":"%s"}' "$phrase" | post /api/v1/session)"
[ "$status" = 200 ] || fail "6 sign-in after restart answered $status"
lines="$(docker logs "$name" 2>&1 | grep -c 'BowerShelf setup code' || true)"
[ "$lines" = 1 ] || fail "6 setup code logged $lines times"
pass "6 account survives a restart and the setup code was logged once"

docker stop "$name" >/dev/null
exit_code="$(docker inspect -f '{{.State.ExitCode}}' "$name")"
[ "$exit_code" = 0 ] || [ "$exit_code" = 143 ] || fail "7 stop ended with $exit_code"
pass "7 stop ended with $exit_code"

refused=0
timeout 30 docker run --name "$name-root" -e BOWERSHELF_PUID=0 "$image" >/dev/null 2>&1 ||
    refused=$?
[ "$refused" = 2 ] || fail "8 BOWERSHELF_PUID=0 ended with $refused"
pass "8 BOWERSHELF_PUID=0 is refused"
