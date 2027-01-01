#!/usr/bin/env bash
# Data made by each earlier release opens in this one with every record and picture kept.
# Usage: scripts/ci/upgrade_check.sh <image>   (run from the repository root, with its tags)
set -euo pipefail

image="${1:?usage: upgrade_check.sh <image>}"
repo="$PWD"
name=bowershelf
base=http://127.0.0.1:8485
published=ghcr.io/passivedesign/bowershelf
work="$(mktemp -d)"
chmod 755 "$work"

E2E_PHRASE="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
echo "::add-mask::$E2E_PHRASE"
export E2E_PHRASE

pass() { echo "PASS upgrade $1"; }
fail() { echo "FAIL upgrade $1" >&2; exit 1; }

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        docker logs "$name" 2>&1 | sed -E 's/(setup code: )[0-9a-f]+/\1****/' || true
    fi
    docker rm -f "$name" >/dev/null 2>&1 || true
    sudo rm -rf "$work" || true
    exit "$status"
}
trap cleanup EXIT

house() { python3 "$repo/scripts/ci/household.py" "$base" "$work/cookies" "$@"; }

start() { # image
    docker rm -f "$name" >/dev/null 2>&1 || true
    docker run -d --name "$name" --dns 127.0.0.1 -p 127.0.0.1:8485:8485 -v "$data:/config" "$1" >/dev/null
    for _ in $(seq 1 90); do
        if [ "$(docker inspect -f '{{.State.Health.Status}}' "$name")" = healthy ]; then
            return 0
        fi
        sleep 1
    done
    fail "$1 is not healthy within 90 s"
}

# As the server's user, so that nothing it opens is left to another.
dump() { docker exec -i -u 1000:1000 "$name" python - "$@" <"$repo/scripts/ci/dump.py"; }
jobs() { docker exec -i -u 1000:1000 "$name" python - show <"$repo/scripts/ci/cover_jobs.py"; }
# A script on the data of a stopped server, with an image's own Python: image, script, arguments.
stopped() {
    local with="$1" script="$2"
    shift 2
    docker run --rm -i -u 1000:1000 --network none -v "$data:/config" --entrypoint python "$with" \
        - "$@" <"$repo/scripts/ci/$script"
}

old_image() { # version
    if docker pull -q "$published:$1" >/dev/null 2>&1; then
        echo "$published:$1"
        return
    fi
    echo "The image of $1 could not be pulled: built from its tag" >&2
    git worktree add "$work/tree-$1" "v$1" >&2
    docker build -t "bowershelf:$1" "$work/tree-$1" >&2
    git worktree remove --force "$work/tree-$1" >&2
    echo "bowershelf:$1"
}

latest_old="$(old_image 1.5.0)" # the newest, and it cannot read this schema

for version in 0.4.0 0.4.1 0.5.0 1.0.0 1.1.0 1.2.0 1.3.0 1.4.0 1.5.0; do
    case "$version" in
        1.5.0) old="$latest_old" ;;
        *) old="$(old_image "$version")" ;;
    esac
    data="$work/$version"
    mkdir "$data"
    rm -f "$work/cookies"
    start "$old"
    code="$(docker logs "$name" 2>&1 | sed -n 's/.*BowerShelf setup code: \([0-9a-f]\{16\}\).*/\1/p')"
    [ -n "$code" ] || fail "$version: no setup code"
    echo "::add-mask::$code"
    house setup "$code"
    house populate
    [ "$version" != 1.5.0 ] || house played
    [ "$version" != 1.3.0 ] || house covered
    before="$(dump)"
    titles="$(house names)"
    docker stop "$name" >/dev/null
    if [ "$version" = 1.3.0 ]; then
        stopped "$old" cover_jobs.py make
        before="$(stopped "$old" dump.py)" # still stopped: no worker can change it in between
    fi

    start "$image"
    after="$(dump "$before")" # before anyone signs in
    python3 - "$before" "$after" "$version" <<'PY' || fail "$version: a record or a picture changed"
import json, sys
before, after = (json.loads(text) for text in sys.argv[1:3])
filled = {"barcode_memory", "lookup_cache"}
if sys.argv[3] == "1.3.0":
    filled.add("cover_jobs")  # what was given up on is queued again: looked at below
changed = [
    name for name, table in before["tables"].items()
    if name not in filled and table != after["tables"][name]
]
assert not changed, f"changed tables: {changed}"
assert before["pictures"] and before["pictures"] == after["pictures"], "pictures"
print(f"{sum(t['rows'] for t in before['tables'].values())} rows and {len(before['pictures'])} pictures")
PY
    listed="$(docker exec "$name" python -m bowershelf backups)"
    [ "$(printf '%s\n' "$listed" | grep -c -- '-upgrade')" = 1 ] || fail "$version: backups listed: $listed"
    counted="$(docker exec "$name" sh -c 'cat /config/backups/*-upgrade/manifest.json')"
    python3 - "$before" "$counted" <<'PY' || fail "$version: the backup's counts differ"
import json, sys
before, manifest = (json.loads(text) for text in sys.argv[1:])
for name, table in before["tables"].items():
    assert manifest["counts"][name] == table["rows"], name
PY
    house summary >/dev/null
    [ "$(house names)" = "$titles" ] || fail "$version: the titles differ"
    pass "$version opens with every record and picture, after a backup"
    if [ "$version" = 1.5.0 ]; then
        key="$(house key Tiebreaker)"
        echo "::add-mask::$key"
        [ "$(house from-app "$key")" = ok ] || fail "1.5.0: an app key does not read what was there"
        said="$(printf '%s\n' "$key" |
            bash -c "set -euo pipefail; $(python3 "$repo/scripts/ci/doc_block.py" "$repo/docs/API.md" app-key)")"
        printf '%s' "$said" | grep -q '"status":"added"' || fail "the documented block said: $said"
        house backup >/dev/null
        found=0
        docker exec "$name" grep -rqF -- "$key" /config || found=$?
        [ "$found" = 1 ] || fail "the key can be read in /config, or grep failed ($found)"
        if docker logs "$name" 2>&1 | grep -qF -- "$key"; then fail "the key is in the log"; fi
        pass "1.5.0 data with an app key: the documented block works, and the key is in no file and no log"
    fi
    if [ "$version" = 1.3.0 ]; then
        # No service resolves here: a real outage, which uses up no tries.
        sleep 5
        kept="$(printf '%s\n' 'Failed Album: waiting 0' 'Refused Album: none' 'Waiting Album: waiting 2')"
        [ "$(jobs)" = "$kept" ] || fail "$version: cover jobs: $(jobs)"
        pass "1.3.0 failed, waiting and refused covers are kept"
    fi

    docker stop "$name" >/dev/null
    refused=0
    said="$(timeout 60 docker run --rm --dns 127.0.0.1 -v "$data:/config" "$latest_old" 2>&1)" || refused=$?
    [ "$refused" != 0 ] && printf '%s' "$said" | grep -q 'newer than this program' ||
        fail "$version: v1.5.0 did not refuse the upgraded data"
    echo "v1.5.0 cannot open it"

    if [ "$version" = 1.5.0 ]; then
        docker start "$name" >/dev/null
        bash -c "set -euo pipefail; $(python3 "$repo/scripts/ci/doc_block.py" "$repo/docs/UPGRADE.md" go-back)"
        start "$latest_old"
        house summary >/dev/null
        [ "$(house names)" = "$titles" ] || fail "1.5.0: titles differ after going back"
        pass "going back with the documented command: 1.5.0 starts and shows every title"
    fi
    docker rm -f "$name" >/dev/null
done
