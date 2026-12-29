"""BoardGameGeek: board games by name.

A search is kept under a digest of its words, because they may be a shop's, and only what
BoardGameGeek answered is in it. Its values are kept as sent.
"""

from collections.abc import Iterator, Sequence
from dataclasses import asdict, replace
from typing import Any
from xml.etree import ElementTree

from bowershelf.lookups.cache import search_key
from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Candidate,
    CoverPicture,
    Found,
    NotFound,
    Results,
    Trouble,
    Unreadable,
    Vendor,
)
from bowershelf.lookups.http import Web, image_address

KEY_NAME = "BOWERSHELF_BGG_TOKEN"
API = "https://boardgamegeek.com/xmlapi2"
PAGE = "https://boardgamegeek.com/boardgame/"
_MOST = 50
_TEXT = 500
_LIST = 100


def get(
    web: Web,
    path: str,
    params: dict[str, str | int],
    *,
    queues: bool = False,
    reads: frozenset[int] = frozenset({200}),
) -> ElementTree.Element:
    headers = {"Authorization": f"Bearer {web.key(KEY_NAME)}"}
    return web.get_xml(BGG, f"{API}{path}", params, headers, queues=queues, reads=reads)


def _things(web: Web, ids: str | int) -> ElementTree.Element:
    """A ``/thing`` reply. An error document can arrive with status 200."""
    reply = get(web, "/thing", {"id": ids})
    if reply.tag != "items":
        raise Trouble("BoardGameGeek had a problem. Try again later")
    return reply


def _probe(web: Web) -> None:
    get(web, "/thing", {"id": 13})


def _probe_cover(web: Web) -> bytes:
    """The picture of one well-known game: the original, or failing that the thumbnail."""
    item = _things(web, 13).find("item")
    for tag in ("image", "thumbnail"):
        address = None if item is None else _picture((item.findtext(tag) or "").strip())
        if address is not None:
            return web.get_image(BGG, address)
    raise NotFound("BoardGameGeek has no picture of it")


BGG = Vendor(
    key="bgg",
    label="BoardGameGeek",
    hosts={"boardgamegeek.com": 5.0, "cf.geekdo-images.com": 2.0},
    probe=_probe,
    cover_probe=_probe_cover,
    needs=(KEY_NAME,),
    image_hosts=("cf.geekdo-images.com",),
    notice="Game data from BoardGameGeek. Powered by BGG.",
    statuses={500: "busy"},  # it throttles with 500 as well as 503
    page="https://boardgamegeek.com/",
)


def number_of(text: str | None, most: int = 10**12) -> int | None:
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
    low = number_of(_value(item, "minplayers"), 999)
    high = number_of(_value(item, "maxplayers"), 999)
    values: dict[str, Any] = {
        "designers": _links(item, "boardgamedesigner"),
        "publishers": _links(item, "boardgamepublisher"),
        "min_players": low,
        "max_players": None if low and high and high < low else high,
        "play_time": number_of(_value(item, "playingtime"), 100_000),
        "min_age": number_of(_value(item, "minage"), 99),
        "expansion_of": ", ".join(_links(item, "boardgameexpansion", inbound=True))[:_TEXT],
    }
    return {key: value for key, value in values.items() if value not in (None, "", [])}


def _picture(url: str) -> str | None:
    return image_address(BGG, url)


def _found(item: ElementTree.Element) -> Found | None:
    """One ``/thing`` item, or ``None`` without an id and a name."""
    number, name = number_of(item.get("id")), _name(item)
    if number is None or not name:
        return None
    thumbnail = (item.findtext("thumbnail") or "").strip()
    original = (item.findtext("image") or "").strip()
    return Found(
        ref=str(number),
        link=f"{PAGE}{number}",
        name=name,
        year=number_of(_value(item, "yearpublished"), 9999),
        barcodes=[],
        details={**_thing(item), "bgg_id": number},
        image=_picture(thumbnail),
        picture=_picture(original),
    )


# The most ids BoardGameGeek takes in one call.
MOST_IDS = 20


def kept(access: Access, refs: Sequence[str]) -> dict[str, Found]:
    """Those already known. No call."""
    access.web.key(KEY_NAME)  # without a key, not even the cache answers
    stored = access.cache.get_many(BGG, [f"thing:{ref}" for ref in refs])
    return {key.removeprefix("thing:"): Found(**value) for key, value in stored.items()}


def things(access: Access, refs: Sequence[str]) -> dict[str, Found]:
    """Up to ``MOST_IDS`` in one call. What is not there is left out."""
    if len(refs) > MOST_IDS:
        raise ValueError(f"At most {MOST_IDS} ids in one call")
    reply = _things(access.web, ",".join(refs))
    wanted = set(refs)
    found = {
        one.ref: one
        for item in reply.findall("item")
        if (one := _found(item)) is not None and one.ref in wanted
    }
    access.cache.put_many(BGG, {f"thing:{ref}": asdict(one) for ref, one in found.items()})
    return found


class GameCover:
    """A game's picture. Asking about one game asks about others that wait, too."""

    key = "bgg"
    batch = MOST_IDS

    def pictures(self, access: Access, ref: str, also: Sequence[str]) -> Iterator[CoverPicture]:
        found = kept(access, [ref]).get(ref)
        if found is None:
            known = kept(access, also)
            batch = [ref, *(other for other in also if other not in known)][:MOST_IDS]
            found = things(access, batch).get(ref)
        if found is None:
            raise NotFound("BoardGameGeek has nothing like that")
        for address in (found.picture, found.image):  # the original, then the thumbnail
            if address is None:
                continue
            try:
                data = access.web.get_image(BGG, address)
            except (NotFound, Unreadable):  # gone, or past the limits
                continue
            yield CoverPicture(data)

    def forget(self, access: Access, ref: str) -> None:
        access.cache.remove(BGG, [f"thing:{ref}"])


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
        reply = get(access.web, "/search", {"query": words, "type": "boardgame,boardgameexpansion"})
        found: dict[int, Candidate] = {}
        for item in reply.findall("item"):
            number, name = number_of(item.get("id")), _name(item)
            if number is None or not name or number in found:
                continue
            year = number_of(_value(item, "yearpublished"), 9999)
            found[number] = Candidate(str(number), name, str(year or ""), f"{PAGE}{number}")
        results = Results(list(found.values())[:_MOST], len(found) > _MOST)
        access.cache.put_many(BGG, {key: asdict(results)})
        return results

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        access.web.key(KEY_NAME)
        number = number_of(ref)
        if number is None:
            raise BadQuery("That is not a BoardGameGeek id")
        key = f"thing:{number}"
        stored = None if fresh else access.cache.get(BGG, key)
        if stored is not None:
            return Found(**stored)
        item = _things(access.web, number).find("item")
        found = None if item is None else _found(item)
        if found is None:
            raise NotFound("BoardGameGeek has nothing like that")
        # Under the id that was asked for.
        details = {**found.details, "bgg_id": number}
        found = replace(found, ref=str(number), link=f"{PAGE}{number}", details=details)
        access.cache.put_many(BGG, {key: asdict(found)})
        return found
