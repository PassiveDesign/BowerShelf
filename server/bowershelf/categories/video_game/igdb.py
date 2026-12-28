"""IGDB: video games by name.

The client secret goes to Twitch in the body of a form, never in an address. The token it
gives is held in memory only. A search is kept under a digest of its words, because they may
be a shop's, and only what IGDB answered is in it.
"""

import re
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from typing import Any

from bowershelf.lookups.cache import search_key
from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Candidate,
    Failed,
    Found,
    NotFound,
    Refused,
    Results,
    Vendor,
)
from bowershelf.lookups.http import Web, image_address

CLIENT_ID = "BOWERSHELF_IGDB_CLIENT_ID"
APP_KEY = "BOWERSHELF_IGDB_CLIENT_SECRET"
AUTH_URL = "https://id.twitch.tv/oauth2/token"
GAMES_URL = "https://api.igdb.com/v4/games"
PAGE = "https://www.igdb.com/"
_MOST = 50
_TEXT = 500
_NAME = 100
_LIST = 100
_FIELDS = (
    "fields name,first_release_date,platforms.name,genres.name,cover.image_id,"
    "involved_companies.company.name,involved_companies.developer,involved_companies.publisher,"
    "release_dates.platform.name,release_dates.y,release_dates.m,release_dates.d;"
)
_IMAGE_ID = re.compile(r"[a-z0-9_]+")
_REF = re.compile(r"([1-9][0-9]{0,11})(?::(.{0,100}))?", re.DOTALL)
# These would end the quoted words, or the statement.
_UNSAFE = re.compile(r'["\\;\x00-\x1f\x7f-\x9f]')


@dataclass(frozen=True)
class Game:
    """What is kept of one game."""

    id: int
    name: str
    year: int | None
    platforms: list[str]
    genres: list[str]
    developer: str
    publisher: str
    dates: list[tuple[str, str]]  # platform, the date of its first release there
    cover: str  # an image id, or ""


def _text(value: object) -> str:
    return value.strip()[:_TEXT] if isinstance(value, str) else ""


def _items(value: object) -> list[dict[str, Any]]:
    items = value if isinstance(value, list) else []
    return [item for item in items[:_LIST] if isinstance(item, dict)]


def _names(value: object) -> list[str]:
    return [name for item in _items(value) if (name := _text(item.get("name"))[:_NAME])]


def _partial(year: object, month: object, day: object) -> str:
    """As much of a date as is real."""
    if type(year) is not int or not 1000 <= year <= 9999:
        return ""
    if type(month) is not int or not 1 <= month <= 12:
        return f"{year:04d}"
    if type(day) is int:
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            pass
    return f"{year:04d}-{month:02d}"


def _year(seconds: object) -> int | None:
    if type(seconds) is not int or not -(10**10) < seconds < 10**10:
        return None
    try:
        return datetime.fromtimestamp(seconds, UTC).year
    except (OverflowError, OSError, ValueError):
        return None


def _game(value: dict[str, Any]) -> Game | None:
    number, name = value.get("id"), _text(value.get("name"))
    if type(number) is not int or not 0 < number < 10**12 or not name:
        return None
    companies = _items(value.get("involved_companies"))

    def company(flag: str) -> str:
        for item in companies:
            made = item.get("company")
            if item.get(flag) is True and isinstance(made, dict) and _text(made.get("name")):
                return _text(made.get("name"))
        return ""

    dates: dict[str, str] = {}
    for item in _items(value.get("release_dates")):
        platform = item.get("platform")
        where = _text(platform.get("name"))[:_NAME] if isinstance(platform, dict) else ""
        when = _partial(item.get("y"), item.get("m"), item.get("d"))
        if where and when and (where not in dates or when < dates[where]):
            dates[where] = when
    cover = value.get("cover")
    image = _text(cover.get("image_id")) if isinstance(cover, dict) else ""
    return Game(
        id=number,
        name=name,
        year=_year(value.get("first_release_date")),
        platforms=_names(value.get("platforms")),
        genres=_names(value.get("genres")),
        developer=company("developer"),
        publisher=company("publisher"),
        dates=list(dates.items()),
        cover=image if _IMAGE_ID.fullmatch(image) else "",
    )


def _stored(value: dict[str, Any]) -> Game:
    return Game(**{**value, "dates": [tuple(pair) for pair in value["dates"]]})


def _token(web: Web) -> str:
    client, secret = web.key(CLIENT_ID), web.key(APP_KEY)

    def make() -> tuple[str, float]:
        form = {"client_id": client, "client_secret": secret, "grant_type": "client_credentials"}
        reply = web.post_form(IGDB, AUTH_URL, form)
        value = reply.get("access_token") if isinstance(reply, dict) else None
        seconds = reply.get("expires_in") if isinstance(reply, dict) else None
        if not isinstance(value, str) or not value or not value.isascii():
            raise Failed("IGDB sent a reply that cannot be read")
        return value, float(seconds) if type(seconds) is int and seconds > 0 else 0.0

    return web.token(IGDB, make)


def _query(web: Web, statement: str) -> list[Game]:
    def ask() -> object:
        headers = {"Client-ID": web.key(CLIENT_ID), "Authorization": f"Bearer {_token(web)}"}
        return web.post_text(IGDB, GAMES_URL, statement, headers)

    token = _token(web)  # a refusal of the key itself is not tried again
    try:
        reply = ask()
    except Refused:
        # The token may have been withdrawn before its time.
        web.forget_token(IGDB)
        if _token(web) == token:
            raise
        reply = ask()
    if not isinstance(reply, list):
        raise Failed("IGDB sent a reply that cannot be read")
    return [game for item in _items(reply) if (game := _game(item))]


def _probe(web: Web) -> None:
    _query(web, "fields id; limit 1;")


IGDB = Vendor(
    key="igdb",
    label="IGDB",
    hosts={"id.twitch.tv": 1.0, "api.igdb.com": 0.25},
    probe=_probe,
    needs=(CLIENT_ID, APP_KEY),
    image_hosts=("images.igdb.com",),
    cache_seconds=86_400,  # a day at most
    notice="Game data from IGDB.com.",
    statuses={400: "refused"},
    page=PAGE,
)


def _image(game: Game) -> str | None:
    if not game.cover:
        return None
    url = f"https://images.igdb.com/igdb/image/upload/t_cover_big/{game.cover}.jpg"
    return image_address(IGDB, url)


def _candidates(games: list[Game]) -> Results:
    """One for each platform: the person picks which they have."""
    found = [
        Candidate(
            ref=f"{game.id}:{platform}" if platform else str(game.id),
            name=game.name,
            detail=" \u00b7 ".join(
                str(part)
                for part in (platform, dict(game.dates).get(platform, "")[:4] or game.year)
                if part
            ),
            link=PAGE,
            image=_image(game),
        )
        for game in games
        for platform in game.platforms or [""]
    ]
    return Results(found[:_MOST], len(found) > _MOST)


class Igdb:
    vendor = IGDB

    def _keys(self, access: Access) -> None:
        access.web.key(CLIENT_ID)  # without the keys, not even the cache answers
        access.web.key(APP_KEY)

    def search(self, access: Access, by: str, text: str) -> Results:
        self._keys(access)
        if by != "text":
            raise BadQuery("IGDB cannot be searched that way")
        words = " ".join(_UNSAFE.sub(" ", text).split())
        if not words:
            raise BadQuery("Type the name of a game")
        key = search_key(words)
        stored = access.cache.get(IGDB, key)
        if stored is not None:
            return _candidates([_stored(item) for item in stored["games"]])
        games = _query(access.web, f'search "{words}"; {_FIELDS} limit {_MOST};')
        kept: dict[str, object] = {key: {"games": [asdict(game) for game in games]}}
        # So that choosing one costs no call.
        kept.update({f"game:{game.id}": asdict(game) for game in games})
        access.cache.put_many(IGDB, kept)
        return _candidates(games)

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        self._keys(access)
        asked = _REF.fullmatch(ref)
        if not asked:
            raise BadQuery("That is not an IGDB game")
        number, platform = int(asked[1]), asked[2] or ""
        key = f"game:{number}"
        stored = None if fresh else access.cache.get(IGDB, key)
        if stored is not None:
            game = _stored(stored)
        else:
            games = _query(access.web, f"{_FIELDS} where id = {number}; limit 1;")
            if not games:
                raise NotFound("IGDB has nothing like that")
            game = games[0]
            access.cache.put_many(IGDB, {key: asdict(game)})
        if platform not in game.platforms:
            platform = ""
        released = dict(game.dates).get(platform, "")
        # The game's first release anywhere is not the year of a platform that was named.
        year = int(released[:4]) if released else None if asked[2] else game.year
        values: dict[str, Any] = {
            "platform": platform,
            "developer": game.developer,
            "publisher": game.publisher,
            "release_date": released,
            "genres": game.genres,
            "igdb_id": game.id,
        }
        return Found(
            ref=str(game.id),
            link=PAGE,
            name=game.name,
            year=year,
            barcodes=[],
            details={key: value for key, value in values.items() if value not in ("", [])},
            image=_image(game),
        )
