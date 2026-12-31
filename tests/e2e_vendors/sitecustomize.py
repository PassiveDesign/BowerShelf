"""Pretend vendors for the browser tests, mounted into one test server by scripts/ci/e2e.sh.

Python loads this by itself at start. It gives the server's one way out a transport that
answers here, so the real server, worker, pacing and pages are used and nothing leaves the
container. Every reply is invented.
"""

import re
import time
from collections import Counter
from collections.abc import Callable
from io import BytesIO
from typing import Any

import httpx2
from PIL import Image

from bowershelf.lookups import http

_QUEUED_TIMES = 2
_ASKED: Counter[tuple[str, str]] = Counter()  # collection calls, by name and part
# What a shop calls a code, by its first digits, and its category.
_SHOP = {
    "401": ("Invented Quest", "Electronics > Video Game Consoles"),
    "402": ("Invented Towers", "Toys & Games > Games > Board Games"),
    "403": ("Invented Puzzle", ""),
}


def _xml(content: str, status: int = 200) -> httpx2.Response:
    return httpx2.Response(status, text=f'<?xml version="1.0" encoding="utf-8"?>{content}')


def _thing(number: int) -> str:
    return (
        f'<item type="boardgame" id="{number}">'
        f"<thumbnail>https://cf.geekdo-images.com/thumb{number}.jpg</thumbnail>"
        f"<image>https://cf.geekdo-images.com/image{number}.jpg</image>"
        f'<name type="primary" value="Pretend Game {number}"/><yearpublished value="1995"/>'
        '<minplayers value="2"/><maxplayers value="4"/></item>'
    )


def _entry(number: int, subtype: str) -> str:
    return (
        f'<item objecttype="thing" objectid="{number}" subtype="{subtype}" collid="{number}">'
        f'<name sortindex="1">Pretend Game {number}</name><yearpublished>1995</yearpublished>'
        '<status own="1"/></item>'
    )


def _collection(params: httpx2.QueryParams) -> httpx2.Response:
    """A person ``pretend-<n>`` owns 40 games and 5 expansions, queued twice for each part."""
    name = params["username"]
    if name == "nobody":
        message = "<message>Invalid username specified</message>"
        return _xml(f"<errors><error>{message}</error></errors>")
    part = "expansion" if "subtype" in params else "base"
    asked = _ASKED[name, part]
    _ASKED[name, part] += 1
    if asked % (_QUEUED_TIMES + 1) < _QUEUED_TIMES:
        return _xml("<message>Your request has been accepted</message>", 202)
    first = int(name.removeprefix("pretend-")) * 1000
    expansions = [_entry(first + number, "boardgameexpansion") for number in range(41, 46)]
    if part == "base":
        entries = [_entry(first + number, "boardgame") for number in range(1, 41)]
        # BoardGameGeek files an expansion among the games too.
        entries.append(_entry(first + 45, "boardgame"))
    else:
        entries = expansions
    return _xml(f'<items totalitems="{len(entries)}">{"".join(entries)}</items>')


def _bgg(request: httpx2.Request) -> httpx2.Response:
    params = request.url.params
    if request.url.path.endswith("/collection"):
        return _collection(params)
    if request.url.path.endswith("/thing"):
        numbers = [int(one) for one in params["id"].split(",")]
        # One game of each collection has no details.
        return _xml(f"<items>{''.join(_thing(n) for n in numbers if n % 1000 != 40)}</items>")
    found = re.search(r"[0-9]+", params.get("query", ""))
    first = (int(found[0]) if found else 9) * 1000
    items = "".join(
        f'<item type="boardgame" id="{number}">'
        f'<name type="primary" value="Pretend Game {number}"/></item>'
        for number in (first + 901, first + 902)
    )
    return _xml(f'<items total="2">{items}</items>')


def _upc(request: httpx2.Request) -> httpx2.Response:
    listed = _SHOP.get(request.url.params.get("upc", "")[:3])
    items = [] if listed is None else [{"title": listed[0], "category": listed[1]}]
    return httpx2.Response(200, json={"code": "OK", "items": items})


# Steam. An account ``pretend-<n>`` owns 30 games numbered from n thousand, ``untimed-<n>`` the
# same with no playing time, ``hidden`` shows nothing and ``nobody`` is not an account.
_STEAM = 76_561_190_000_000_000  # below the range Steam gives to people
_PC = "PC (Microsoft Windows)"


def _steam(request: httpx2.Request) -> httpx2.Response:
    params = request.url.params
    if "ResolveVanityURL" in request.url.path:
        word, _, digits = params["vanityurl"].partition("-")
        kinds = {"pretend": 1, "untimed": 2, "hidden": 3}
        if word not in kinds:
            return httpx2.Response(200, json={"response": {"success": 42}})
        account = str(_STEAM + int(digits or 0) * 10 + kinds[word])
        return httpx2.Response(200, json={"response": {"success": 1, "steamid": account}})
    number, kind = divmod(int(params["steamid"]) - _STEAM, 10)
    if kind == 3:
        return httpx2.Response(200, json={"response": {}})
    games = []
    for one in range(1, 31):
        app = number * 1000 + one
        name = f"Pretend Steam {app} Demo" if one == 25 else f"Pretend Steam {app}"
        game: dict[str, Any] = {"appid": app, "name": name, "playtime_forever": 0}
        if kind == 1 and one <= 3:
            game |= {"playtime_forever": one * 90, "rtime_last_played": 1_600_000_000}
        games.append(game)
    return httpx2.Response(200, json={"response": {"game_count": 30, "games": games}})


def _igdb_about_steam(request: httpx2.Request) -> httpx2.Response | None:
    """Of each account's games, number 23 is two games, and 24 and 25 are not known.
    A game here is its Steam number times ten, and one more.
    """
    path, question = request.url.path, request.content.decode()
    if path.endswith("/external_game_sources"):
        return httpx2.Response(200, json=[{"id": 7, "name": "Steam"}])
    if path.endswith("/external_games"):
        rows = [
            {"uid": uid, "game": int(uid) * 10 + which}
            for uid in re.findall(r'"([0-9]+)"', question)
            if int(uid) % 1000 not in (24, 25)
            for which in ((1, 2) if int(uid) % 1000 == 23 else (1,))
        ]
        return httpx2.Response(200, json=rows)
    asked = re.search(r"where id = \(([0-9,]+)\)", question)
    if asked is None:
        return None
    found = [
        {
            "id": game,
            "name": f"Pretend Steam {game // 10}" + (" Remade" if game % 10 == 2 else ""),
            "platforms": [{"name": _PC}],
            "release_dates": [{"platform": {"name": _PC}, "y": 2015}],
            "game_type": 0,
        }
        for game in map(int, asked[1].split(","))
    ]
    return httpx2.Response(200, json=found)


def _igdb(request: httpx2.Request) -> httpx2.Response:
    if (about := _igdb_about_steam(request)) is not None:
        return about
    games: list[dict[str, Any]] = [
        {"id": number, "name": f"Pretend Video {number}", "platforms": [{"name": "Console One"}]}
        for number in (1, 2)
    ]
    return httpx2.Response(200, json=games)


# Covers. A Discogs number's last digit says by which route its cover is found: 1 the release
# itself, 2 the release's group, 3 the group linked to the Discogs master, 4 none.
_RELEASE = "11111111-1111-4111-8111-"
_GROUP = "22222222-2222-4222-8222-"


def _picture(width: int, height: int, colour: tuple[int, int, int]) -> httpx2.Response:
    out = BytesIO()
    Image.new("RGB", (width, height), colour).save(out, "JPEG")
    return httpx2.Response(200, content=out.getvalue())


def _discogs(request: httpx2.Request) -> httpx2.Response:
    if not request.url.path.startswith("/releases/"):
        return httpx2.Response(200, json={"pagination": {"page": 1, "pages": 1}, "results": []})
    number = int(request.url.path.rsplit("/", 1)[1])
    release: dict[str, Any] = {
        "id": number,
        "title": f"Pretend Album {number}",
        "images": [{"type": "primary", "uri": f"https://i.discogs.com/{number}.jpg"}],
    }
    if number % 10 == 3:
        release["master_id"] = number
    return httpx2.Response(200, json=release)


def _musicbrainz(request: httpx2.Request) -> httpx2.Response:
    path = request.url.path
    if path.startswith("/ws/2/release/"):
        number = int(path.rsplit("-", 1)[1])
        reply: dict[str, Any] = {"id": f"{_RELEASE}{number:012d}"}
        if number % 10 == 2:
            reply["release-group"] = {"id": f"{_GROUP}{number:012d}"}
        return httpx2.Response(200, json=reply)
    resource = request.url.params["resource"]
    number = int(resource.rsplit("/", 1)[1])
    if "/master/" in resource and number % 10 == 3:
        group = {"release_group": {"id": f"{_GROUP}{number:012d}"}}
        return httpx2.Response(200, json={"relations": [group]})
    if "/release/" in resource and number % 10 in (1, 2):
        release = {"release": {"id": f"{_RELEASE}{number:012d}"}}
        return httpx2.Response(200, json={"relations": [release]})
    return httpx2.Response(404)


def _archive(request: httpx2.Request) -> httpx2.Response:
    kind, mbid = request.url.path.split("/")[1:3]
    digit = int(mbid.rsplit("-", 1)[1]) % 10
    if digit not in ((1,) if kind == "release" else (2, 3)):
        return httpx2.Response(404)
    return _picture(500, 500, (150, 60, 60) if kind == "release" else (60, 120, 70))


def _open_library(request: httpx2.Request) -> httpx2.Response:
    key = request.url.params["bibkeys"]
    number = int(key.removeprefix("OLID:OL").removesuffix("M"))
    details = {
        "title": f"Pretend Book {number}",
        "authors": [{"name": "Writer One"}],
        "covers": [number],
    }
    return httpx2.Response(200, json={key: {"details": details}})


def _open_library_cover(request: httpx2.Request) -> httpx2.Response:
    number = request.url.path.rsplit("/", 1)[1].partition("-")[0]
    location = f"https://ia1.us.archive.org/items/{number}.jpg"
    return httpx2.Response(302, headers={"Location": location})


def _scryfall(request: httpx2.Request) -> httpx2.Response:
    card = request.url.path.rsplit("/", 1)[1]
    base = "https://cards.scryfall.io"
    return httpx2.Response(
        200,
        json={
            "object": "card",
            "id": card,
            "name": "Pretend Card",
            "set": "inv",
            "set_name": "Invented Set",
            "collector_number": "1",
            "image_uris": {"small": f"{base}/small/1.jpg", "normal": f"{base}/normal/1.jpg"},
        },
    )


_HOSTS: dict[str, Callable[[httpx2.Request], httpx2.Response]] = {
    "musicbrainz.org": _musicbrainz,
    "coverartarchive.org": _archive,
    "openlibrary.org": _open_library,
    "covers.openlibrary.org": _open_library_cover,
    "ia1.us.archive.org": lambda request: _picture(300, 450, (60, 80, 150)),
    "cf.geekdo-images.com": lambda request: _picture(500, 500, (170, 130, 40)),
    "api.scryfall.com": _scryfall,
    "cards.scryfall.io": lambda request: _picture(488, 680, (110, 70, 140)),
    "boardgamegeek.com": _bgg,
    "api.upcitemdb.com": _upc,
    "api.igdb.com": _igdb,
    "api.steampowered.com": _steam,
    "api.discogs.com": _discogs,
    "id.twitch.tv": lambda request: httpx2.Response(
        200, json={"access_token": "invented", "expires_in": 3600, "token_type": "bearer"}
    ),
}


def _answer(request: httpx2.Request) -> httpx2.Response:
    time.sleep(1)  # slow, as the real ones can be
    return _HOSTS[request.url.host](request)


_made = http.Web.__init__


def _pretending(web: http.Web, *args: Any, **kwargs: Any) -> None:
    _made(web, *args, **kwargs)
    if web._transport is None:
        web._transport = httpx2.MockTransport(_answer)


http.Web.__init__ = _pretending  # type: ignore[assignment]
