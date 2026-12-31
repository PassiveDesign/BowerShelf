#!/usr/bin/env bash
# Run the browser tests against the built image.
# Usage: scripts/ci/e2e.sh <image> [playwright arguments]   (run from the repository root)
# E2E_SOURCE: the source tree that matches the image, by default this one.
set -euo pipefail

image="${1:?usage: e2e.sh <image> [playwright arguments]}"
shift
source_tree="${E2E_SOURCE:-$PWD}"
run="bowershelf-e2e-$$"
work="$(mktemp -d)"
servers="main unknown big vendors covers old alone games"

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

# An invented key, for the pretend Steam. No page and no request may ever show it.
steam_key=pretendsteamkey

# The server, and only the server, is given the invented category.
registry="$source_tree/server/bowershelf/categories/registry.py"
anchor='    "bowershelf.categories.vinyl",'
sed "s/^$anchor\$/&\n    \"bowershelf.categories.stamps\",/" "$registry" >"$work/registry.py"
grep -q 'bowershelf.categories.stamps' "$work/registry.py" || fail "the category line was not added"
chmod 644 "$work/registry.py"

# The web app of the release before, served by this server: what a phone still has.
old_web="$work/old-web"
old_dist="$work/old-dist"
new_dist="$work/new-dist"
before=ghcr.io/passivedesign/bowershelf:1.4.0
if ! docker pull -q "$before" >/dev/null 2>&1; then
    echo "The image of 1.4.0 could not be pulled: built from its tag" >&2
    git worktree add "$work/tree-1.4.0" v1.4.0 >&2
    before=bowershelf:1.4.0
    docker build -t "$before" "$work/tree-1.4.0" >&2
    git worktree remove --force "$work/tree-1.4.0" >&2
fi
web_of() { # image folder
    local made
    made="$(docker create "$1")"
    docker cp "$made:/app/web/dist" "$2" >/dev/null
    docker rm "$made" >/dev/null
    chmod -R a+rX "$2"
}
web_of "$before" "$old_dist"
web_of "$image" "$new_dist"
cp -r "$old_dist" "$old_web"
chmod 755 "$work" "$old_web"
export E2E_OLD_WEB="$old_web" E2E_OLD_DIST="$old_dist" E2E_NEW_DIST="$new_dist"

E2E_PASSPHRASE="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
echo "::add-mask::$E2E_PASSPHRASE"
export E2E_PASSPHRASE
export E2E_MAIN_URL=http://127.0.0.1:9100
export E2E_UNKNOWN_URL=http://127.0.0.1:9101
export E2E_BIG_URL=http://127.0.0.1:9102
export E2E_VENDORS_URL=http://127.0.0.1:9103
export E2E_COVERS_URL=http://127.0.0.1:9104
export E2E_OLD_URL=http://127.0.0.1:9105
export E2E_ALONE_URL=http://127.0.0.1:9107
export E2E_GAMES_URL=http://127.0.0.1:9106
export E2E_GAMES_CONTAINER="$run-games"
export E2E_COVERS_CONTAINER="$run-covers"
export E2E_BIG_CONTAINER="$run-big"
export E2E_MAIN_CONTAINER="$run-main"

# Eight new servers with empty data, and their setup codes. Run from the repository root.
start_all() {
    local code
    # Has a key, so that the import page is there; nothing it asks can be reached.
    start main 9100 -e "BOWERSHELF_STEAM_API_KEY=$steam_key"
    start unknown 9101 \
        -v "$source_tree/tests/dummy_category/stamps:/app/server/bowershelf/categories/stamps:ro" \
        -v "$work/registry.py:/app/server/bowershelf/categories/registry.py:ro"
    start big 9102
    # Pretend vendors answer inside this one: its keys are invented, and it reaches nobody.
    start vendors 9103 \
        -e BOWERSHELF_DISCOGS_TOKEN=invented -e BOWERSHELF_BGG_TOKEN=invented \
        -e BOWERSHELF_IGDB_CLIENT_ID=invented -e BOWERSHELF_IGDB_CLIENT_SECRET=invented \
        -e "BOWERSHELF_STEAM_API_KEY=$steam_key" \
        -v "$PWD/tests/e2e_vendors/sitecustomize.py:/app/server/sitecustomize.py:ro"
    # The same pretend vendors, with covers of books and board games switched on.
    start covers 9104 \
        -e BOWERSHELF_DISCOGS_TOKEN=invented -e BOWERSHELF_BGG_TOKEN=invented \
        -e BOWERSHELF_STORE_COVERS=openlibrary,bgg \
        -v "$PWD/tests/e2e_vendors/sitecustomize.py:/app/server/sitecustomize.py:ro"
    # An old app has playing times to live with, which only an import makes.
    start old 9105 -v "$old_web:/app/web/dist:ro" \
        -e BOWERSHELF_IGDB_CLIENT_ID=invented -e BOWERSHELF_IGDB_CLIENT_SECRET=invented \
        -e "BOWERSHELF_STEAM_API_KEY=$steam_key" \
        -v "$PWD/tests/e2e_vendors/sitecustomize.py:/app/server/sitecustomize.py:ro"
    # Set up like "vendors", with one person only.
    start alone 9107 \
        -e BOWERSHELF_DISCOGS_TOKEN=invented -e BOWERSHELF_BGG_TOKEN=invented \
        -e BOWERSHELF_IGDB_CLIENT_ID=invented -e BOWERSHELF_IGDB_CLIENT_SECRET=invented \
        -e "BOWERSHELF_STEAM_API_KEY=$steam_key" \
        -v "$PWD/tests/e2e_vendors/sitecustomize.py:/app/server/sitecustomize.py:ro"
    # Filled with 10,000 games.
    start games 9106
    E2E_GAMES_CODE="$(setup_code games)"
    E2E_OLD_CODE="$(setup_code old)"
    E2E_ALONE_CODE="$(setup_code alone)"
    E2E_MAIN_CODE="$(setup_code main)"
    E2E_UNKNOWN_CODE="$(setup_code unknown)"
    E2E_BIG_CODE="$(setup_code big)"
    E2E_VENDORS_CODE="$(setup_code vendors)"
    E2E_COVERS_CODE="$(setup_code covers)"
    for code in "$E2E_MAIN_CODE" "$E2E_UNKNOWN_CODE" "$E2E_BIG_CODE" "$E2E_VENDORS_CODE" \
        "$E2E_COVERS_CODE" "$E2E_OLD_CODE" "$E2E_ALONE_CODE" "$E2E_GAMES_CODE"; do
        [ -n "$code" ] || fail "no setup code in a log"
        echo "::add-mask::$code"
    done
    export E2E_MAIN_CODE E2E_UNKNOWN_CODE E2E_BIG_CODE E2E_VENDORS_CODE E2E_COVERS_CODE
    export E2E_OLD_CODE E2E_ALONE_CODE E2E_GAMES_CODE
}

start_all
cd web
npx playwright test "$@"
