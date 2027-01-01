#!/usr/bin/env bash
# Back up, damage /config, and restore with the documented commands themselves.
# Usage: scripts/ci/restore_check.sh <image>   (run from the repository root)
set -euo pipefail

image="${1:?usage: restore_check.sh <image>}"
repo="$PWD"
name=bowershelf
full=bowershelf-full
base=http://127.0.0.1:8485
work="$(mktemp -d)"
chmod 755 "$work"
flavor=start

E2E_PHRASE="$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')"
echo "::add-mask::$E2E_PHRASE"
export E2E_PHRASE

pass() { echo "PASS $flavor $1"; }
fail() { echo "FAIL $flavor $1" >&2; exit 1; }

cleanup() {
    status=$?
    if [ "$status" -ne 0 ]; then
        for one in "$name" "$full"; do
            echo "--- $one container log ---"
            docker logs "$one" 2>&1 | sed -E 's/(setup code: )[0-9a-f]+/\1****/' || true
        done
    fi
    docker rm -f -v "$name" "$full" >/dev/null 2>&1 || true
    sudo rm -rf "$work" /mnt/user/backups/bowershelf || true
    exit "$status"
}
trap cleanup EXIT

# The documented command of one name, run exactly as it is written.
documented() { bash -c "set -euo pipefail; $(python3 "$repo/scripts/ci/doc_block.py" "$repo/$1" "$2")"; }

healthy() { # container
    for _ in $(seq 1 120); do
        if [ "$(docker inspect -f '{{.State.Health.Status}}' "$1")" = healthy ]; then
            return 0
        fi
        sleep 1
    done
    fail "$1 is not healthy within 120 s"
}

house() { python3 "$repo/scripts/ci/household.py" "$base" "$work/cookies" "$@"; }

setup_code() { docker logs "$1" 2>&1 | sed -n 's/.*BowerShelf setup code: \([0-9a-f]\{16\}\).*/\1/p' | tail -n 1; }

# A shell or a Python in a container of its own on the same /config, as root.
on_config() { docker run --rm --volumes-from "$name" --entrypoint sh "$image" -c "$1"; }
python_on_config() { docker run --rm --volumes-from "$name" --entrypoint python "$image" -c "$1"; }

checksum() {
    on_config "find /config -type f ! -name .running ! -name '*.db-shm' -exec sha256sum {} + | sort -k 2 | sha256sum"
}

newest() {
    python_on_config 'from pathlib import Path
from bowershelf.backups import Backups
from bowershelf.clock import SystemClock
from datetime import UTC
print(Backups(Path("/config"), SystemClock(), UTC, "UTC").good()[0].name)'
}

flip() { # file below /config
    python_on_config "from pathlib import Path
path = Path('/config') / '$1'
data = bytearray(path.read_bytes())
data[len(data) // 2] ^= 255
path.write_bytes(data)"
}

# After each restore: the same records and pictures, everyone signed out, phones start again.
restored() { # what was broken
    healthy "$name"
    [ "$(house status-of GET /home)" = 401 ] || fail "3 the old sign-in still works after $1"
    [ "$(house since "$cursor")" = 410 ] || fail "3 a later cursor is accepted after $1"
    [ "$(house summary)" = "$before" ] || fail "3 counts or pictures differ after $1"
    strangers="$(docker exec "$name" find /config \( ! -user "$uid" -o ! -group "$gid" \))"
    [ -z "$strangers" ] || fail "3 not owned by $uid:$gid after $1: $strangers"
    docker exec "$name" sh -c 'ls -d /config/before-restore-*' >/dev/null ||
        fail "3 the data before the restore was not kept after $1"
    pass "3 restored after $1: same counts and pictures, signed out, 410, owned by $uid:$gid"
}

start_readme() {
    uid=1000 gid=1000
    data="$work/compose/config"
    mkdir "$work/compose"
    cp "$repo/docker-compose.yml" "$work/compose/"
    docker tag "$image" ghcr.io/passivedesign/bowershelf:1.6.0
    grep -q 'bowershelf:1\.6\.0' "$work/compose/docker-compose.yml" ||
        sed -i 's#\(image: ghcr.io/passivedesign/bowershelf:\).*#\11.6.0#' "$work/compose/docker-compose.yml"
    (cd "$work/compose" && documented README.md compose)
}

start_unraid() {
    uid=99 gid=100
    data="$work/appdata"
    mkdir "$data"
    docker run -d --name "$name" --dns 127.0.0.1 -e BOWERSHELF_PUID=99 -e BOWERSHELF_PGID=100 \
        -p 127.0.0.1:8485:8485 -v "$work/appdata:/config" "$image" >/dev/null
}

check() {
    local code broken backup victim count
    rm -f "$work/cookies"
    healthy "$name"
    code="$(setup_code "$name")"
    [ -n "$code" ] || fail "no setup code"
    echo "::add-mask::$code"
    house setup "$code"
    for title in "Album One" "Album Two" "Album Three"; do house add "$title" >/dev/null; done
    docker exec -i -u "$uid:$gid" "$name" python - covers 2 <"$repo/scripts/ci/furnish.py"

    house backup >/dev/null
    documented docs/BACKUP.md list | tee "$work/list"
    grep -q ' 3 titles  10 pictures' "$work/list" || fail "1 the list does not show the backup"
    before="$(house summary)"
    pass "1 backed up and listed: $(printf '%s' "$before" | python3 -c 'import json,sys; d=json.load(sys.stdin); print(d["counts"], len(d["pictures"]), "pictures")')"

    house add "After The Backup" >/dev/null
    cursor="$(house cursor)"
    for broken in "a database cut short" "everything but the backups removed" "an empty /config"; do
        case "$broken" in
            a*database*)
                docker stop "$name" >/dev/null
                on_config 'rm -f /config/bowershelf.db-wal /config/bowershelf.db-shm && truncate -s 100 /config/bowershelf.db'
                ;;
            everything*)
                docker stop "$name" >/dev/null
                on_config 'find /config -mindepth 1 -maxdepth 1 ! -name backups -exec rm -rf {} +'
                ;;
            *)
                rm -rf "$work/copy" && mkdir "$work/copy"
                (cd "$work/copy" && documented docs/BACKUP.md copy-out)
                docker stop "$name" >/dev/null
                on_config 'find /config -mindepth 1 -maxdepth 1 -exec rm -rf {} +'
                docker start "$name" >/dev/null
                healthy "$name"
                (cd "$work/copy" && documented docs/BACKUP.md copy-back)
                ;;
        esac
        documented docs/BACKUP.md restore
        restored "$broken"
    done

    if docker run --rm --volumes-from "$name" "$(docker inspect -f '{{.Image}}' "$name")" \
        restore latest 2>"$work/refused"; then
        fail "4 a restore beside a running server was accepted"
    fi
    grep -q 'still running' "$work/refused" || fail "4 refused for another reason: $(cat "$work/refused")"
    healthy "$name"
    pass "4 a restore without the stop is refused and the server goes on"

    backup="$(newest)"
    flip "backups/$backup/bowershelf.db"
    refused "one byte of the database"
    flip "backups/$backup/bowershelf.db"
    victim="$(on_config 'cd /config && ls backups/pictures/*/*.jpg | head -n 1')"
    flip "$victim"
    refused "one picture"
    house summary >/dev/null
    house backup >/dev/null
    python_on_config "import hashlib; from pathlib import Path
path = Path('/config') / '$victim'
assert hashlib.sha256(path.read_bytes()).hexdigest() == path.stem" || fail "5 the picture was not repaired"
    pass "5 the next backup repaired the damaged picture"
}

refused() { # what is damaged
    local sum
    docker stop "$name" >/dev/null
    sum="$(checksum)"
    if documented docs/BACKUP.md restore; then
        fail "5 a backup with $1 damaged was restored"
    fi
    [ "$(checksum)" = "$sum" ] || fail "5 /config changed although $1 was damaged"
    docker start "$name" >/dev/null
    healthy "$name"
    pass "5 refused with $1 damaged, nothing changed, and the server starts again"
}

limits() {
    local older names first code status listed
    house summary >/dev/null
    docker exec -i -u "$uid:$gid" "$name" python - photos 600 <"$repo/scripts/ci/furnish.py"
    older="$(docker exec "$name" sh -c 'ls /config/backups' | grep -c -- '-asked' || true)"
    docker update --cpus 0.1 "$name" >/dev/null
    python3 "$repo/scripts/ci/household.py" "$base" "$work/cookies" backup >/dev/null 2>&1 &
    for _ in $(seq 1 600); do
        # Looked for on the host: a container would be too slow to see it.
        if sudo sh -c "ls -d '$data'/backups/.making-*" >/dev/null 2>&1; then break; fi
        sleep 0.05
    done
    docker kill "$name" >/dev/null
    wait || true
    on_config 'ls -d /config/backups/.making-*' >/dev/null || fail "6 the backup was not killed half-way"
    docker update --cpus 2 "$name" >/dev/null
    docker start "$name" >/dev/null
    healthy "$name"
    listed="$(documented docs/BACKUP.md list | grep -c -- '-asked' || true)"
    [ "$listed" = "$older" ] || fail "6 $listed listed where $older were good before"
    house summary >/dev/null
    house backup >/dev/null
    if on_config 'ls -d /config/backups/.making-*' >/dev/null 2>&1; then
        fail "6 the unfinished one is still there"
    fi
    pass "6 a killed backup is never listed, and the next one succeeds and removes it"

    docker run -d --name "$full" --dns 127.0.0.1 --tmpfs /config/backups:size=8m \
        -p 127.0.0.1:8486:8485 "$image" >/dev/null
    healthy "$full"
    code="$(setup_code "$full")"
    echo "::add-mask::$code"
    local other=(python3 "$repo/scripts/ci/household.py" http://127.0.0.1:8486 "$work/cookies-full")
    "${other[@]}" setup "$code"
    "${other[@]}" add "Album One" >/dev/null
    status="$("${other[@]}" backup)"
    case "$status" in
        *"not enough room"*) ;;
        *) fail "7 the status says $status" ;;
    esac
    [ "$("${other[@]}" title "Still Works")" = 201 ] || fail "7 a title could not be added"
    curl --silent --fail --max-time 10 http://127.0.0.1:8486/api/health >/dev/null || fail "7 health"
    docker rm -f -v "$full" >/dev/null
    pass "7 a full disk is said in words and the app goes on"

    house summary >/dev/null
    first="$(documented docs/BACKUP.md list | awk 'NF > 3 && !/damaged/ {last = $1} END {print last}')"
    for _ in $(seq 1 15); do house backup >/dev/null; done
    names="$(documented docs/BACKUP.md list | grep -vc damaged)"
    [ "$names" = 14 ] || fail "8 $names backups are listed"
    if documented docs/BACKUP.md list | grep -q "^$first "; then
        fail "8 the first one is still there"
    fi
    python_on_config 'from pathlib import Path
from datetime import UTC
from bowershelf.backups import Backups, verify
from bowershelf.clock import SystemClock
backups = Backups(Path("/config"), SystemClock(), UTC, "UTC")
for backup in backups.good():
    verify(backups.folder / backup.name, backup)' || fail "8 one does not pass its check"
    pass "8 the fifteenth backup removed the oldest, and all 14 pass the full check"

    # As the root that Unraid's terminal is. Into an empty folder: the run before left its own.
    sudo rm -rf /mnt/user/backups/bowershelf
    sudo bash -c "set -euo pipefail; $(python3 "$repo/scripts/ci/doc_block.py" "$repo/docs/BACKUP.md" copy-out-unraid)"
    held="$(on_config "cd /config/backups && find . -type f -exec sha256sum {} + | sort -k 2 | sha256sum")"
    copied="$(sudo sh -c 'cd /mnt/user/backups/bowershelf && find . -type f -exec sha256sum {} + | sort -k 2 | sha256sum')"
    [ "$held" = "$copied" ] || fail "9 the copy differs"
    pass "9 copy-out-unraid holds the same files"
}

sudo mkdir -p /mnt/user
sudo chown "$(id -u)" /mnt/user

for flavor in as-in-the-README as-on-Unraid; do
    docker rm -f -v "$name" >/dev/null 2>&1 || true
    if [ "$flavor" = as-in-the-README ]; then start_readme; else start_unraid; fi
    check
    limits
    docker rm -f -v "$name" >/dev/null
done
