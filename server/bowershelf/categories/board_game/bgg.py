"""BoardGameGeek: board games by name.

A search is kept under a digest of its words, because they may be a shop's, and only what
BoardGameGeek answered is in it. Its values are kept as sent.
"""

from dataclasses import asdict
from typing import Any
from xml.etree import ElementTree

from bowershelf.lookups.cache import search_key
from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Candidate,
    Found,
    NotFound,
    Results,
    Vendor,
)
from bowershelf.lookups.http import Web, image_address

KEY_NAME = "BOWERSHELF_BGG_TOKEN"
API = "https://boardgamegeek.com/xmlapi2"
PAGE = "https://boardgamegeek.com/boardgame/"
_MOST = 50
_TEXT = 500
_LIST = 100


def _get(web: Web, path: str, params: dict[str, str | int]) -> ElementTree.Element:
    headers = {"Authorization": f"Bearer {web.key(KEY_NAME)}"}
    return web.get_xml(BGG, f"{API}{path}", params, headers)


def _probe(web: Web) -> None:
    _get(web, "/thing", {"id": 13})


BGG = Vendor(
    key="bgg",
    label="BoardGameGeek",
    hosts={"boardgamegeek.com": 5.0},
    probe=_probe,
    needs=(KEY_NAME,),
    image_hosts=("cf.geekdo-images.com",),
    notice="Game data from BoardGameGeek. Powered by BGG.",
    statuses={500: "busy"},  # it throttles with 500 as well as 503
    page="https://boardgamegeek.com/",
)


def _number(text: str | None, most: int = 10**12) -> int | None:
    """``0`` means not given."""
    if not text or not text.isascii() or not text.isdecimal() or len(text) > 13:
        return None
    number = int(text)
    return number if 0 < number <= most else None


def _value(item: ElementTree.Element, tag: str) -> str | None:
    found = item.find(tag)
    return None if found is None else found.get("value")


def _name(item: ElementTree.Element) -> str:
    for name in item.findall("name"):
        if name.get("type") == "primary":
            return (name.get("value") or "").strip()[:_TEXT]
    return ""


def _links(item: ElementTree.Element, kind: str, *, inbound: bool = False) -> list[str]:
    return [
        value
        for link in item.findall("link")
        if link.get("type") == kind and (not inbound or link.get("inbound") == "true")
        if (value := (link.get("value") or "").strip()[:_TEXT])
    ][:_LIST]


def _thing(item: ElementTree.Element) -> dict[str, Any]:
    low, high = _number(_value(item, "minplayers"), 999), _number(_value(item, "maxplayers"), 999)
    values: dict[str, Any] = {
        "designers": _links(item, "boardgamedesigner"),
        "publishers": _links(item, "boardgamepublisher"),
        "min_players": low,
        "max_players": None if low and high and high < low else high,
        "play_time": _number(_value(item, "playingtime"), 100_000),
        "min_age": _number(_value(item, "minage"), 99),
        "expansion_of": ", ".join(_links(item, "boardgameexpansion", inbound=True))[:_TEXT],
    }
    return {key: value for key, value in values.items() if value not in (None, "", [])}


def _picture(url: str) -> str | None:
    return image_address(BGG, url)


class Bgg:
    vendor = BGG

    def search(self, access: Access, by: str, text: str) -> Results:
        access.web.key(KEY_NAME)  # without a key, not even the cache answers
        if by != "text":
            raise BadQuery("BoardGameGeek cannot be searched that way")
        words = " ".join(text.split())
        key = search_key(words)
        stored = access.cache.get(BGG, key)
        if stored is not None:
            return Results([Candidate(**item) for item in stored["candidates"]], stored["more"])
        reply = _get(
            access.web, "/search", {"query": words, "type": "boardgame,boardgameexpansion"}
        )
        found: dict[int, Candidate] = {}
        for item in reply.findall("item"):
            number, name = _number(item.get("id")), _name(item)
            if number is None or not name or number in found:
                continue
            year = _number(_value(item, "yearpublished"), 9999)
            found[number] = Candidate(str(number), name, str(year or ""), f"{PAGE}{number}")
        results = Results(list(found.values())[:_MOST], len(found) > _MOST)
        access.cache.put_many(BGG, {key: asdict(results)})
        return results

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        access.web.key(KEY_NAME)
        number = _number(ref)
        if number is None:
            raise BadQuery("That is not a BoardGameGeek id")
        key = f"thing:{number}"
        stored = None if fresh else access.cache.get(BGG, key)
        if stored is not None:
            return Found(**stored)
        item = _get(access.web, "/thing", {"id": number}).find("item")
        if item is None or not _name(item):
            raise NotFound("BoardGameGeek has nothing like that")
        thumbnail = (item.findtext("thumbnail") or "").strip()
        found = Found(
            ref=str(number),
            link=f"{PAGE}{number}",
            name=_name(item),
            year=_number(_value(item, "yearpublished"), 9999),
            barcodes=[],
            details={**_thing(item), "bgg_id": number},
            image=_picture(thumbnail),
        )
        access.cache.put_many(BGG, {key: asdict(found)})
        return found
