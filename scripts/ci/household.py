"""An invented household, made and read through the API of a running container.

Used by restore_check.sh and upgrade_check.sh. Standard library only, so that it runs on the
CI runner and works against every released version. The pass phrase is in ``E2E_PHRASE``.

Usage: household.py <base address> <state file> <command> [words]
"""

import hashlib
import json
import os
import struct
import sys
import time
import urllib.error
import urllib.request
import zlib
from http.cookiejar import LWPCookieJar
from pathlib import Path
from typing import Any
from uuid import uuid4


class Server:
    def __init__(self, base: str, state: str) -> None:
        self.base = base
        self.cookies = LWPCookieJar(state)
        if Path(state).exists():
            self.cookies.load(ignore_discard=True)
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookies))
        self.csrf = "1"

    def request(
        self, method: str, path: str, body: Any = None, media: str = "application/json"
    ) -> tuple[int, bytes]:
        data = (
            body if isinstance(body, bytes) else None if body is None else json.dumps(body).encode()
        )
        headers = {"X-BowerShelf-CSRF": self.csrf}
        if data is not None:
            headers["Content-Type"] = media
        asked = urllib.request.Request(  # noqa: S310 - the address of the container under test
            f"{self.base}/api/v1{path}", data=data, headers=headers, method=method
        )
        try:
            with self.opener.open(asked, timeout=60) as reply:
                return reply.status, reply.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def call(
        self, method: str, path: str, body: Any = None, media: str = "application/json"
    ) -> Any:
        status, data = self.request(method, path, body, media)
        if status >= 300:
            raise SystemExit(f"{method} {path} answered {status}: {data[:300]!r}")
        return json.loads(data) if data else None

    def keep(self, reply: dict[str, Any]) -> None:
        self.csrf = reply["csrf_token"]
        self.cookies.save(ignore_discard=True)

    def sign_in(self, username: str = "first") -> None:
        body = {"username": username, "password": os.environ["E2E_PHRASE"]}
        self.keep(self.call("POST", "/session", body))

    def resume(self) -> None:
        self.csrf = self.call("GET", "/session")["csrf_token"]

    def feed(self) -> tuple[list[dict[str, Any]], str]:
        changes: list[dict[str, Any]] = []
        since = "0"
        while True:
            page = self.call("GET", f"/sync?since={since}&limit=500")
            changes += page["changes"]
            since = page["next"]
            if not page["has_more"]:
                return changes, since


def png(seed: str) -> bytes:
    """A small picture that differs for each name."""
    colours = hashlib.sha256(seed.encode()).digest()
    rows = b"".join(
        b"\0" + bytes(colours[(y // 8 * 3 + x // 8) % 30] for x in range(48) for _ in range(3))
        for y in range(48)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", 48, 48, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


def title(name: str, **more: Any) -> dict[str, Any]:
    return {
        "category": "vinyl",
        "name": name,
        "details": {"artists": ["Artist One"], "label": "Label One"},
        "copies": [{"owner": "shared"}],
        **more,
    }


def add(server: Server, name: str) -> str:
    """A title with a copy and a photo of it. Prints the title's id."""
    made = server.call("POST", "/titles", title(name))
    copy = made["copies"][0]["id"]
    server.call("POST", f"/copies/{copy}/photos", png(name), "image/png")
    return str(made["id"])


def populate(server: Server) -> None:
    """A little of everything that 0.4.0 and later can hold. No vendor's ids, so no cover job."""
    person = {
        "username": "second",
        "display_name": "Second",
        "password": os.environ["E2E_PHRASE"],
    }
    server.call("POST", "/users", person)
    shelf = server.call("POST", "/locations", {"name": "Shelf"})["id"]
    add(server, "Album One")
    held = {"owner": "shared", "location_id": shelf, "price_cents": 1500, "currency": "AUD"}
    second = server.call("POST", "/titles", title("Album Two", copies=[held]))
    server.call("POST", f"/copies/{second['copies'][0]['id']}/photos", png("two"), "image/png")
    server.call("POST", "/titles", title("Wanted Album", copies=[], wishlist={"priority": 1}))
    gone = server.call("POST", "/titles", title("Deleted Album"))
    server.call("DELETE", f"/titles/{gone['id']}?version=1")
    user = server.call("GET", "/session")["user"]["id"]
    entries = [
        {"type": "scan", "id": str(uuid4()), "data": {"code": "4006381333931", "owner": "shared"}},
        {
            "type": "title",
            "id": str(uuid4()),
            "data": title("Album One", copies=[{"id": str(uuid4()), "owner": "shared"}]),
        },
    ]
    reply = server.call("POST", "/sync/additions", {"user_id": user, "entries": entries})
    refused = [r for r in reply["results"] if r["status"] != "added"]
    if refused:
        raise SystemExit(f"not added: {refused}")


def covered(server: Server) -> None:
    """Three records with a vendor's id, so that there are covers to look for."""
    for number, name in enumerate(("Waiting Album", "Failed Album", "Refused Album"), 4201):
        details = {"artists": ["Artist One"], "discogs_id": number}
        server.call("POST", "/titles", title(name, details=details))


def summary(server: Server) -> dict[str, Any]:
    """How many of each live record there are, and a hash of every picture."""
    changes, _ = server.feed()
    live: dict[tuple[str, str], dict[str, Any]] = {}
    for change in changes:
        key = (change["type"], change["id"])
        if change["op"] == "delete":
            live.pop(key, None)
        else:
            live[key] = change["data"]
    counts: dict[str, int] = {}
    pictures = {}
    for kind, record_id in live:
        counts[kind] = counts.get(kind, 0) + 1
        if kind in ("photo", "cover"):
            for size in ("large", "small"):
                status, data = server.request("GET", f"/{kind}s/{record_id}?size={size}")
                if status != 200:
                    raise SystemExit(f"a {kind} answered {status}")
                pictures[f"{kind}/{record_id}/{size}"] = hashlib.sha256(data).hexdigest()
    return {"counts": counts, "pictures": pictures}


def backup(server: Server) -> dict[str, Any]:
    """ "Back up now", and wait for it. Prints what the server says afterwards."""
    server.call("POST", "/backups", {})
    for _ in range(600):
        status: dict[str, Any] = server.call("GET", "/backups")
        if not status["running"]:
            return status
        time.sleep(0.5)
    raise SystemExit("the backup did not end")


def played(server: Server) -> None:
    """What 1.5.0 knows of board games: one owned and one sold but still wanted, with plays,
    a deleted play and a rating.
    """
    people = [person["id"] for person in server.call("GET", "/users")]

    def game(name: str, **details: Any) -> dict[str, Any]:
        body = title(name, category="board_game", details=details)
        made: dict[str, Any] = server.call("POST", "/titles", body)
        return made

    def play(made: dict[str, Any], *who: str) -> str:
        body = {"title_id": made["id"], "played_on": "2025-12-03", "user_ids": list(who)}
        return str(server.call("POST", "/plays", body)["id"])

    owned = game("Invented Game", bgg_id=13)
    play(owned, people[0])
    play(owned, *people)
    server.call("DELETE", f"/plays/{play(owned, people[1])}?version=1")
    server.call("PUT", f"/titles/{owned['id']}/rating", {"version": 0, "half_stars": 9})
    sold = game("Invented Sold Game")
    play(sold, people[0])
    server.call("POST", "/wishlist", {"title_id": sold["id"]})
    server.call("DELETE", f"/copies/{sold['copies'][0]['id']}?version=1")


def from_app(server: Server, key: str) -> None:
    """What a program with this key reads, asked without any cookie."""

    def ask(path: str) -> tuple[int, Any]:
        headers = {"Authorization": f"Bearer {key}"}
        asked = urllib.request.Request(f"{server.base}/api/v1{path}", headers=headers)  # noqa: S310
        try:
            with urllib.request.urlopen(asked, timeout=60) as reply:  # noqa: S310
                return reply.status, json.loads(reply.read())
        except urllib.error.HTTPError as error:
            return error.code, None

    def items(path: str) -> list[dict[str, Any]]:
        status, body = ask(path)
        if status != 200:
            raise SystemExit(f"{path} answered {status}")
        found: list[dict[str, Any]] = body["items"]
        return found

    games = items("/app/games")
    said = {game["name"]: game["owned"] for game in games}
    if said != {"Invented Game": "now", "Invented Sold Game": "before"}:
        raise SystemExit(f"games: {said}")
    people = items("/app/people")
    if len(people) != 2 or any(set(person) != {"id", "display_name"} for person in people):
        raise SystemExit(f"people: {people}")
    board = {game["id"] for game in games}
    theirs = server.call("GET", "/plays?limit=200")["items"]
    wanted = sorted(play["id"] for play in theirs if play["title_id"] in board)
    plays = items("/app/plays?limit=200")
    if len(wanted) != 3 or sorted(play["id"] for play in plays) != wanted:
        raise SystemExit(f"plays: {plays}")
    if any(play["app"] is not None for play in plays):
        raise SystemExit("a play from before says it came from an app")
    if ask("/home")[0] != 403:
        raise SystemExit("the key reaches Home")


def main() -> None:
    base, state, command, *words = sys.argv[1:]
    server = Server(base, state)
    if command == "setup":
        body = {
            "code": words[0],
            "username": "first",
            "display_name": "First",
            "password": os.environ["E2E_PHRASE"],
        }
        server.keep(server.call("POST", "/setup", body))
        return
    if command == "status-of":  # with the old cookie, as it is
        print(server.request(words[0], words[1])[0])
        return
    if command == "since":  # signed in afresh, with a cursor from before
        server.sign_in()
        print(server.request("GET", f"/sync?since={words[0]}")[0])
        return
    if command in ("summary", "cursor"):
        server.sign_in()
    else:
        server.resume()
    if command == "add":
        print(add(server, words[0]))
    elif command == "populate":
        populate(server)
    elif command == "covered":
        covered(server)
    elif command == "played":
        played(server)
    elif command == "key":
        asked = {"name": words[0], "permissions": ["read", "record"]}
        print(server.call("POST", "/keys", asked)["key"])
    elif command == "from-app":
        from_app(server, words[0])
        print("ok")
    elif command == "names":
        print(json.dumps(sorted(item["name"] for item in server.call("GET", "/titles")["items"])))
    elif command == "title":
        server.call("POST", "/titles", title(words[0]))
        print(201)
    elif command == "summary":
        print(json.dumps(summary(server), sort_keys=True))
    elif command == "cursor":
        print(server.feed()[1])
    elif command == "backup":
        print(json.dumps(backup(server)))
    else:
        raise SystemExit(f"no command {command}")


if __name__ == "__main__":
    main()
