"""Steam: the games an account owns.

The key goes in a header, and only if that is refused in the address, which is then never part
of a log line or an error: see ``lookups/http.py``. The account is asked about and not kept.
"""

import re
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from bowershelf.categories.contract import Collected, ImportRow, Listing
from bowershelf.lookups.contract import (
    Access,
    Found,
    Hidden,
    NoAccount,
    Refused,
    Unreadable,
    Vendor,
)
from bowershelf.lookups.http import Web

KEY = "BOWERSHELF_STEAM_API_KEY"
HOST = "api.steampowered.com"
OWNED_URL = f"https://{HOST}/IPlayerService/GetOwnedGames/v1/"
NAME_URL = f"https://{HOST}/ISteamUser/ResolveVanityURL/v1/"
# A library of many thousands is one large reply.
MOST_BYTES = 64 * 1024 * 1024
SECONDS = 90
READ_SECONDS = 30
_ID = re.compile(r"[0-9]{17}")
_NAME = re.compile(r"[^/\s?#]{1,64}")
_PAGE = re.compile(
    r"(?:https?://)?(?:www\.)?steamcommunity\.com/(profiles|id)/([^/?#\s]+)/?(?:[?#]\S*)?",
    re.IGNORECASE,
)
# Steam has counted playing since 2003.
_FIRST_DATE = int(datetime(2003, 1, 1, tzinfo=UTC).timestamp())
# Names of things that are not games, for what IGDB does not say.
_NOT_A_GAME = re.compile(
    r"\b(?:demo|playtest|test server|dedicated server|soundtrack|sdk)\b", re.IGNORECASE
)

PARTS = ("games",)
MESSAGES = {
    "unknown_account": "Steam does not know that account. Check the id, address or custom name",
    "hidden": "Steam listed no games. That does not mean there are none: the game details are"
    " probably hidden. On Steam open your profile, Edit Profile, Privacy Settings, and set Game"
    " details to Public. It can take a few minutes. You can hide them again after the import.",
    "refused": "Steam refused this server's key. Settings, Lookups, Check tells more",
    "empty": "Steam listed no games that can be read. Nothing here was changed",
}
STATEMENT = (
    "BowerShelf asks Steam for the games you own, with the hours played and when each was last"
    " played, and asks IGDB for the names and details of those games.",
    "The games, hours, dates and Steam's numbers for them are kept on this BowerShelf server"
    " only, in the country where it stands. Your Steam id or name is not kept.",
    "Your Steam game details must be public while the import runs.",
    "BowerShelf is not affiliated with, or endorsed by, Valve. Steam's data comes as is.",
    "Never enter a Steam password. BowerShelf does not ask for one.",
)


def account_of(text: str) -> tuple[str, str]:
    """``("id", digits)`` or ``("name", custom name)``. An address is taken apart, never
    fetched.
    """
    text = text.strip()
    if page := _PAGE.fullmatch(text):
        kind, value = page[1].lower(), page[2]
        if kind == "profiles" and _ID.fullmatch(value):
            return "id", value
        if kind == "id" and _NAME.fullmatch(value):
            return "name", value
    elif _ID.fullmatch(text):
        return "id", text
    elif _NAME.fullmatch(text):
        return "name", text
    raise NoAccount("That is not a Steam account")


def _ask(web: Web, url: str, params: Mapping[str, str], **limits: Any) -> object:
    """With the key in a header. Once refused, the key goes in the address, as Steam's own
    pages show it; what worked is remembered.
    """
    key = web.key(KEY)
    way = web.remembered.get(STEAM.key)
    if way != "address":
        try:
            reply = web.get_json(STEAM, url, params, {"x-webapi-key": key}, **limits)
        except Refused:
            if way == "header":
                raise
        else:
            web.remembered[STEAM.key] = "header"
            return reply
    reply = web.get_json(STEAM, url, {**params, "key": key}, **limits)
    web.remembered[STEAM.key] = "address"
    return reply


def _response(reply: object) -> dict[str, Any]:
    response = reply.get("response") if isinstance(reply, dict) else None
    if not isinstance(response, dict):
        raise Unreadable("Steam sent a reply that cannot be read")
    return response


def _steam_id(web: Web, account: str) -> str:
    kind, value = account_of(account)
    if kind == "id":
        return value
    found = _response(_ask(web, NAME_URL, {"vanityurl": value}))
    number = found.get("steamid")
    if found.get("success") != 1 or not isinstance(number, str) or not _ID.fullmatch(number):
        raise NoAccount("Steam does not know that name")
    return number


def _row(game: object, latest: int) -> ImportRow | None:
    """One game, or ``None`` when it has no usable number."""
    if not isinstance(game, dict):
        return None
    number = game.get("appid")
    if type(number) is not int or not 0 < number < 2**32:
        return None
    name = game.get("name")
    name = name.strip()[:500] if isinstance(name, str) else ""
    minutes = game.get("playtime_forever")
    played = game.get("rtime_last_played")
    return ImportRow(
        line=0,
        cells={},
        name=name or f"Steam app {number}",
        row_key=f"steam:{number}",
        like_key=f"steam:{number}",
        quantity=1,
        wants=(str(number),),
        # Missing is not zero: it is not known.
        minutes=minutes if type(minutes) is int and 0 <= minutes < 10**9 else None,
        last_played=played if type(played) is int and _FIRST_DATE <= played <= latest else None,
    )


def ask(access: Access, account: str, part: str) -> Listing:
    number = _steam_id(access.web, account)
    reply = _ask(
        access.web,
        OWNED_URL,
        {
            "steamid": number,
            "include_appinfo": "true",
            "include_played_free_games": "true",
            "skip_unvetted_apps": "false",
        },
        limit=MOST_BYTES,
        seconds=SECONDS,
        read_seconds=READ_SECONDS,
    )
    response = _response(reply)
    games = response.get("games", [])
    said = response.get("game_count")
    if not isinstance(games, list):
        raise Unreadable("Steam sent a reply that cannot be read")
    said = said if type(said) is int and said >= 0 else None
    # Hidden details answer with nothing at all. An empty list is never "owns nothing".
    if not games and not said:
        raise Hidden("Steam listed no games")
    latest = int((access.web.now() + timedelta(days=1)).timestamp())
    found = [_row(game, latest) for game in games]
    rows = [row for row in found if row is not None]
    return Listing(rows, len(games), said, len(found) - len(rows))


def join(listings: Mapping[str, Listing]) -> Collected:
    listing = listings["games"]
    rows: dict[str, ImportRow] = {}
    for row in listing.rows:
        rows.setdefault(row.row_key, row)
    notes: list[str] = []
    short = listing.said is not None and listing.sent < listing.said
    if short:
        notes.append(
            f"Steam says there are {listing.said} games and listed {listing.sent}. Some are"
            " missing from this list"
        )
    if listing.unread:
        notes.append(f"{listing.unread} of Steam's entries could not be read")
    numbered = [replace(row, line=line) for line, row in enumerate(rows.values(), 1)]
    doubtful = ("",) if short or listing.unread else ()
    return Collected(numbered, tuple(notes), doubtful)


def apart(name: str, found: Found | None) -> bool:
    """Demos, tools and the like: what IGDB calls an add-on, or what the name says where IGDB
    says nothing.
    """
    if found is not None:
        return found.extra
    return bool(_NOT_A_GAME.search(name))


def _probe(web: Web) -> None:
    # A made-up name: any answer means that the key works, and no person is looked up.
    _ask(web, NAME_URL, {"vanityurl": "bowershelf-check"})


STEAM = Vendor(
    "steam",
    "Steam",
    {HOST: 1.0},
    _probe,
    needs=(KEY,),
    notice="Not affiliated with, or endorsed by, Valve.",
)
