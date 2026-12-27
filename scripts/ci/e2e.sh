#!/usr/bin/env bash
# Run the browser tests against the built image.
# Usage: scripts/ci/e2e.sh <image>   (run from the repository root)
set -euo pipefail

image="${1:?usage: e2e.sh <image>}"
run="bowershelf-e2e-$$"
work="$(mktemp -d)"
servers="main unknown big"

fail() { echo "FAIL $1" >&2; exit 1; }

cleanup() {
    status=$?
    for server in $servers; do
        if [ "$status" -ne 0 ]; then
            echo "--- $server container log ---"
            docker logs "$run-$server" 2>&1 | sed -E 's/(setup code: )[0-9a-f]+/\1****/' || true
        fi
        docker rm -f "$run-$server" >/dev/null 2>&1 || true
        docker volume rm "$run-$server" >/dev/null 2>&1 || true
    done
    rm -rf "$work"
    exit "$status"
}
trap cleanup EXIT

start() { # name port [docker run options]
    local server="$1" port="$2"
    shift 2
    docker volume create "$run-$server" >/dev/null
    # No vendor name resolves in the test servers, so no test can reach one.
    docker run -d --name "$run-$server" --dns 127.0.0.1 \
        -e BOWERSHELF_PUID=12345 -e BOWERSHELF_PGID=23456 -e "BOWERSHELF_PORT=$port" \
        -p "127.0.0.1:$port:$port" -v "$run-$server:/config" "$@" "$image" >/dev/null
    for _ in $(seq 1 60); do
        if [ "$(docker inspect -f '{{.State.Health.Status}}' "$run-$server")" = healthy ]; then
            return 0
        fi
        sleep 1
    done
    fail "$server is not healthy within 60 s"
}

setup_code() {
    docker logs "$run-$1" 2>&1 | sed -n 's/.*BowerShelf setup code: \([0-9a-f]\{16\}\).*/\1/p'
}

# The server, and only the server, is given the invented category.
registry=server/bowershelf/categories/registry.py
anchor='    "bowershelf.categories.vinyl",'
sed "s/^$anchor\$/&\n    \"bowershelf.categories.stamps\",/" "$registry" >"$work/registry.py"
grep -q 'bowershelf.categories.stamps' "$work/registry.py" || fail "the category line was not added"
chmod 644 "$work/registry.py"

E2E_PASSPHRASE="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
echo "::add-mask::$E2E_PASSPHRASE"
export E2E_PASSPHRASE
export E2E_MAIN_URL=http://127.0.0.1:9100
export E2E_UNKNOWN_URL=http://127.0.0.1:9101
export E2E_BIG_URL=http://127.0.0.1:9102
export E2E_BIG_CONTAINER="$run-big"

# Three new servers with empty data, and their setup codes. Run from the repository root.
start_all() {
    local code
    start main 9100
    start unknown 9101 \
        -v "$PWD/tests/dummy_category/stamps:/app/server/bowershelf/categories/stamps:ro" \
        -v "$work/registry.py:/app/server/bowershelf/categories/registry.py:ro"
    start big 9102
    E2E_MAIN_CODE="$(setup_code main)"
    E2E_UNKNOWN_CODE="$(setup_code unknown)"
    E2E_BIG_CODE="$(setup_code big)"
    for code in "$E2E_MAIN_CODE" "$E2E_UNKNOWN_CODE" "$E2E_BIG_CODE"; do
        [ -n "$code" ] || fail "no setup code in a log"
        echo "::add-mask::$code"
    done
    export E2E_MAIN_CODE E2E_UNKNOWN_CODE E2E_BIG_CODE
}

remove_all() {
    local server
    for server in $servers; do
        docker rm -f "$run-$server" >/dev/null
        docker volume rm "$run-$server" >/dev/null
    done
}

start_all
(cd web && npx playwright test)

if [ "${E2E_REPEAT:-0}" -gt 1 ]; then
    # Global setup makes the first person again, so it needs servers nobody has used.
    remove_all
    start_all
    echo "REPEAT the two repaired tests $E2E_REPEAT times"
    (cd web && npx playwright test --project phone --project desktop --repeat-each "$E2E_REPEAT" \
        --grep 'eight categories fit without scrolling the page|a queue sent twice adds nothing twice')
fi
