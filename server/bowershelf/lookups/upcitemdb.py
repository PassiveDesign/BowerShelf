"""UPCitemdb: the title a shop gives a code, to search for by name.

Its replies and its titles are never stored: nothing here touches the cache.
"""

import re
import unicodedata

from bowershelf.lookups.contract import Access, NotFound, ShopFind, Vendor
from bowershelf.lookups.http import Web

API = "https://api.upcitemdb.com/prod/trial/lookup"
# The code in UPCitemdb's own examples.
_PROBE_CODE = "4002293401102"
_PLATFORMS = (
    "playstation 5",
    "ps5",
    "playstation 4",
    "ps4",
    "playstation 3",
    "ps3",
    "xbox series x",
    "xbox one",
    "xbox 360",
    "nintendo switch",
    "nintendo ds",
    "nintendo 3ds",
    "wii u",
    "wii",
)
_SELLING = (
    "brand new",
    "factory sealed",
    "free shipping",
    "for free",
    "video games",
    "video game",
    "board games",
    "board game",
    "strategy game",
    "family game",
)


def _phrases(words: tuple[str, ...]) -> str:
    return "|".join(re.escape(word) for word in words)


_NOISE = re.compile(rf"\b(?:{_phrases(_PLATFORMS + _SELLING)})\b", re.IGNORECASE)
# Words of their own only at the end: they also begin real titles.
_TRAILING = re.compile(r"(?:^|\s)\b(?:new|sealed|used)$", re.IGNORECASE)
_OFFER = re.compile(r"^buy (.+?) and get .+$", re.IGNORECASE)
_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]")
_PARTS = re.compile(r" [-|\u2013] ")
_EDGES = " .,;:-\u2013\u2014|/\\+*_~&#"
_LONGEST = 200
_LONGEST_CATEGORY = 500


def _spaced(text: str) -> str:
    return " ".join(text.split())


def _quietened(part: str) -> str:
    """A part without its noise, or "" when it was nothing but noise."""
    left = _spaced(_NOISE.sub(" ", part)).strip(_EDGES)
    while True:
        shorter = _TRAILING.sub("", left).strip(_EDGES)
        if shorter == left:
            return left
        left = shorter


def clean(title: str) -> str:
    """A shop listing's title as words to search for."""
    first = _spaced(unicodedata.normalize("NFKC", title))
    text = _OFFER.sub(r"\1", first)
    text = _spaced(_BRACKETS.sub(" ", text))
    kept = next((left for part in _PARTS.split(text) if (left := _quietened(part))), "")
    return kept[:_LONGEST].strip() or first[:_LONGEST]


def levels(category: str) -> list[str]:
    """A shop's category, ``A > B > C``, as its levels without their case."""
    return [level.strip().casefold() for level in category.split(">")]


def _ask(web: Web, code: str) -> object:
    return web.get_json(UPCITEMDB, API, {"upc": code})


def _probe(web: Web) -> None:
    _ask(web, _PROBE_CODE)


UPCITEMDB = Vendor(
    key="upcitemdb",
    label="UPCitemdb",
    hosts={"api.upcitemdb.com": 10.0},
    probe=_probe,
    notice="Shop titles from UPCitemdb.",
    first_wait=60,  # going on while it says to wait makes it wait longer
    remaining_header="X-RateLimit-Remaining",
    reset_header="X-RateLimit-Reset",
    page="https://www.upcitemdb.com/",
)


class Titles:
    vendor = UPCITEMDB

    def find(self, access: Access, code: str) -> ShopFind:
        if len(code) == 13 and code.startswith("0"):
            code = code[1:]
        try:
            reply = _ask(access.web, code)
        except NotFound:
            return ShopFind()
        items = reply.get("items") if isinstance(reply, dict) else None
        first = items[0] if isinstance(items, list) and items else None
        title = first.get("title") if isinstance(first, dict) else None
        if not isinstance(title, str) or not title.strip():
            return ShopFind()
        category = first.get("category") if isinstance(first, dict) else None
        kind = _spaced(category)[:_LONGEST_CATEGORY] if isinstance(category, str) else ""
        return ShopFind(clean(title), kind)


TITLES = Titles()
