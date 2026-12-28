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

page="$(curl --silent --fail --max-time 10 -H 'Accept: text/html' "$base/")" || fail "9 no page at /"
script="$(printf '%s' "$page" | grep -o '/assets/[^"]*\.js' | head -n 1)"
[ -n "$script" ] || fail "9 the page names no script"
headers="$(curl --silent --fail --max-time 10 --output /dev/null --dump-header - "$base$script")" ||
    fail "9 the script $script is not served"
case "$headers" in *immutable*) ;; *) fail "9 the script is not marked immutable" ;; esac
docker exec -u 12345:23456 "$name" sh -c 'touch /config/photos/.check && rm /config/photos/.check' ||
    fail "9 /config/photos cannot be written by the server's user"
pass "9 the web app is served and photos can be stored"

site=/opt/venv/lib/python3.12/site-packages
libs="$(docker exec "$name" ls "$site/pillow.libs")" || fail "10 no pillow.libs in the image"
[ -n "$libs" ] || fail "10 pillow.libs is empty"
known='libXau|libXdmcp|libavif|libbrotlicommon|libbrotlidec|libbsd|libfreetype|libharfbuzz|libjpeg'
known="$known|liblcms2|liblzma|libmd|libopenjp2|libpng16|libsharpyuv|libtiff|libwebp|libwebpdemux"
known="$known|libwebpmux|libxcb|libzstd"
extra="$(printf '%s\n' "$libs" | sed 's/-.*//' | grep -vxE "$known" || true)"
[ -z "$extra" ] || fail "10 unreviewed library in Pillow: $extra"
docker exec "$name" test -s "$site/pillow-13.0.0.dist-info/licenses/LICENSE" ||
    fail "10 Pillow's licence file is missing"
notices="$(curl --silent --fail --max-time 10 "$base/third-party.txt")" || fail "10 no third-party.txt"
for text in 'Independent JPEG Group' 'FreeType Team' 'libbsd 0.12.2' 'libmd 1.1.0' 'barcode-detector 3.2.6' 'zxing-wasm 3.1.9' \
    'zxing-cpp (in' 'libzueci (in' 'Bjoern Hoehrmann' 'stb_image (in' 'Emscripten runtime (in' 'musl (in' 'LLVM libc++'; do
    case "$notices" in *"$text"*) ;; *) fail "10 notice missing: $text" ;; esac
done
pass "10 bundled libraries are known and their notices ship"

docker exec "$name" python -c '
import httpcore2
assert httpcore2.default_ssl_context().cert_store_stats()["x509_ca"] > 0
' || fail "11 no certificate authorities for outgoing calls"
for package in httpx2-2.18.2 httpcore2-2.18.2 truststore-0.10.5; do
    docker exec "$name" sh -c "test -s $site/$package.dist-info/licenses/LICENSE*" ||
        fail "11 licence file missing: $package"
done
live="$(docker run --rm --network none --entrypoint python "$image" /app/scripts/live_check.py)" &&
    fail "11 the live check passed without a network"
printf '%s\n' "$live" | grep -qx 'SKIP Discogs: BOWERSHELF_DISCOGS_TOKEN is not set' ||
    fail "11 the live check did not run: $live"
pass "11 outgoing calls can be verified and the live check ships"

worker="$(curl --silent --fail --max-time 10 --dump-header "/tmp/$name.head" "$base/sw.js")" || fail "12 no /sw.js"
grep -qi '^cache-control: no-cache' "/tmp/$name.head" || fail "12 /sw.js may be cached"
grep -qi '^content-type: text/javascript' "/tmp/$name.head" || fail "12 /sw.js is not JavaScript"
rm -f "/tmp/$name.head"
case "$worker" in *__VERSION__*|*__FILES__*|*__READER__*) fail "12 /sw.js was not filled in" ;; esac
case "$worker" in *"$script"*) ;; *) fail "12 /sw.js does not list $script" ;; esac
pass "12 the service worker lists the built app"

reader="$(printf '%s\n' "$worker" | sed -n 's/^const READER = \[\(.*\)\];$/\1/p' | tr -d '"' | tr ',' ' ')"
files="$(printf '%s\n' "$worker" | grep '^const FILES = ')"
[ "$(printf '%s' "$reader" | wc -w)" = 2 ] || fail "13 /sw.js names these reader files: $reader"
for file in $reader; do
    case "$files" in *"$file"*) fail "13 every browser would download $file" ;; esac
    type="$(curl --silent --fail --max-time 10 --output "/tmp/$name.reader" --write-out '%{content_type}' "$base$file")" ||
        fail "13 $file is not served"
    case "$file $type" in
        *.js\ text/javascript*|*.wasm\ application/wasm*) ;;
        *) fail "13 $file is sent as $type" ;;
    esac
    echo "SIZE $file $(wc -c <"/tmp/$name.reader") bytes, $(gzip -9 -c "/tmp/$name.reader" | wc -c) gzip"
    rm -f "/tmp/$name.reader"
done
pass "13 the barcode reader is served from here and is not in the app's own list"

docker exec "$name" python -c 'import zoneinfo; zoneinfo.ZoneInfo("Australia/Sydney")' ||
    fail "14 the image knows no time zones"
pass "14 time zone names are known"

docker stop "$name" >/dev/null
exit_code="$(docker inspect -f '{{.State.ExitCode}}' "$name")"
[ "$exit_code" = 0 ] || [ "$exit_code" = 143 ] || fail "7 stop ended with $exit_code"
pass "7 stop ended with $exit_code"

refused=0
timeout 30 docker run --name "$name-root" -e BOWERSHELF_PUID=0 "$image" >/dev/null 2>&1 ||
    refused=$?
[ "$refused" = 2 ] || fail "8 BOWERSHELF_PUID=0 ended with $refused"
pass "8 BOWERSHELF_PUID=0 is refused"
