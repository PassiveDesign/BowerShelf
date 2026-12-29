"""Scryfall: printings of cards by name, by set and number, or many at once.

Prices are never read, so none can be cached or shown.
"""

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict, dataclass
from typing import Any
from urllib.parse import quote
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Candidate,
    CoverPicture,
    Failed,
    Found,
    NotFound,
    Results,
    Vendor,
)
from bowershelf.lookups.http import Web, image_address

API = "https://api.scryfall.com"
PAGE = "https://scryfall.com/card"
BATCH = 75
_PROBE = "/cards/isd/51"
# The full picture only: a crop would cut off the artist and the copyright line.
_PICTURES = ("normal", "grid", "large", "display", "png")


def _probe(web: Web) -> None:
    web.get_json(SCRYFALL, f"{API}{_PROBE}")


SCRYFALL = Vendor(
    key="scryfall",
    label="Scryfall",
    hosts={"api.scryfall.com": 0.5, ".scryfall.io": 0.1},
    probe=_probe,
    image_hosts=("cards.scryfall.io",),
    notice="Card data and images from Scryfall.",
    page="https://scryfall.com/",
)


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Face(_Reply):
    name: str | None = None
    mana_cost: str | None = None
    type_line: str | None = None
    colors: list[str] | None = None
    image_uris: dict[str, str] | None = None


class _Card(_Reply):
    id: str
    name: str
    set: str
    collector_number: str
    set_name: str | None = None
    released_at: str | None = None
    rarity: str | None = None
    mana_cost: str | None = None
    type_line: str | None = None
    colors: list[str] | None = None
    finishes: list[str] | None = None
    image_status: str | None = None
    image_uris: dict[str, str] | None = None
    card_faces: list[_Face] | None = None


class _List(_Reply):
    data: list[_Card] = Field(default_factory=list)
    has_more: bool = False


@dataclass(frozen=True)
class Face:
    name: str
    mana_cost: str
    type_line: str


@dataclass(frozen=True)
class Card:
    id: str
    name: str
    set: str
    set_name: str
    collector_number: str
    released_at: str
    rarity: str
    mana_cost: str
    type_line: str
    colours: list[str]
    faces: list[Face]
    finishes: list[str]
    image: str | None


def _picture(versions: dict[str, str] | None) -> str | None:
    return next((versions[name] for name in _PICTURES if versions and versions.get(name)), None)


def _joined(parts: Sequence[str | None]) -> str:
    return " // ".join(part for part in parts if part)


def _card(reply: _Card) -> Card:
    faces = reply.card_faces or []
    image = None
    if reply.image_status not in ("missing", "placeholder"):
        front = faces[0].image_uris if faces else None
        image = image_address(SCRYFALL, _picture(reply.image_uris) or _picture(front))
    colours = reply.colors
    if colours is None:
        colours = [colour for face in faces for colour in face.colors or []]
    return Card(
        id=reply.id,
        name=reply.name,
        set=reply.set,
        set_name=reply.set_name or "",
        collector_number=reply.collector_number,
        released_at=reply.released_at or "",
        rarity=reply.rarity or "",
        mana_cost=(
            reply.mana_cost
            if reply.mana_cost is not None
            else _joined([face.mana_cost for face in faces])
        ),
        type_line=reply.type_line or _joined([face.type_line for face in faces]),
        colours=colours,
        faces=[Face(f.name or "", f.mana_cost or "", f.type_line or "") for f in faces],
        finishes=reply.finishes or [],
        image=image,
    )


def _stored(value: dict[str, Any]) -> Card:
    return Card(**{**value, "faces": [Face(**face) for face in value["faces"]]})


def pair(set_code: str, number: str) -> tuple[str, str]:
    """How a printing is told apart, whatever the case it was written in."""
    return set_code.casefold(), number.casefold()


def _print_key(set_code: str, number: str) -> str:
    return "print:" + "/".join(pair(set_code, number))


def _keep(access: Access, cards: Sequence[Card]) -> None:
    items: dict[str, object] = {}
    for card in cards:
        items[f"id:{card.id}"] = items[_print_key(card.set, card.collector_number)] = asdict(card)
    access.cache.put_many(SCRYFALL, items)


def _parsed[Model: _Reply](model: type[Model], value: object) -> Model:
    try:
        return model.model_validate(value)
    except ValidationError:
        raise Failed("Scryfall sent a reply that cannot be read") from None


def _one(access: Access, key: str, path: str, fresh: bool) -> Card:
    stored = None if fresh else access.cache.get(SCRYFALL, key)
    if stored is not None:
        return _stored(stored)
    card = _card(_parsed(_Card, access.web.get_json(SCRYFALL, f"{API}{path}")))
    _keep(access, [card])
    return card


def card(access: Access, card_id: str, fresh: bool = False) -> Card:
    try:
        known = str(UUID(card_id))
    except ValueError:
        raise BadQuery("That is not a Scryfall card") from None
    return _one(access, f"id:{known}", f"/cards/{known}", fresh)


def printing(access: Access, set_code: str, number: str) -> Card:
    path = f"/cards/{quote(set_code.lower(), safe='')}/{quote(number, safe='')}"
    return _one(access, _print_key(set_code, number), path, fresh=False)


def printings(access: Access, pairs: Sequence[tuple[str, str]]) -> dict[tuple[str, str], Card]:
    """Many printings by set and number. What Scryfall does not have is left out."""
    wanted: dict[tuple[str, str], tuple[str, str]] = {}
    for asked in pairs:
        wanted.setdefault(pair(*asked), asked)  # sent as it was first written
    keys = {_print_key(*item): key for key, item in wanted.items()}
    stored = access.cache.get_many(SCRYFALL, list(keys))
    found = {keys[key]: _stored(value) for key, value in stored.items()}
    missing = [item for key, item in wanted.items() if key not in found]
    for start in range(0, len(missing), BATCH):
        body = {
            "identifiers": [
                {"set": set_code.lower(), "collector_number": number}
                for set_code, number in missing[start : start + BATCH]
            ]
        }
        reply = access.web.post_json(SCRYFALL, f"{API}/cards/collection", body)
        cards = [_card(item) for item in _parsed(_List, reply).data]
        _keep(access, cards)
        # A miss moves everything after it, so a place in the reply says nothing.
        for item in cards:
            key = pair(item.set, item.collector_number)
            if key in wanted:
                found[key] = item
    return found


def _link(item: Card) -> str:
    return f"{PAGE}/{quote(item.set, safe='')}/{quote(item.collector_number, safe='')}"


def _candidate(item: Card) -> Candidate:
    parts = (
        item.set_name,
        f"{item.set.upper()} {item.collector_number}",
        item.rarity,
        item.released_at[:4],
    )
    return Candidate(
        ref=item.id,
        name=item.name,
        detail=" \u00b7 ".join(part for part in parts if part),
        link=_link(item),
        image=item.image,
    )


def found(item: Card, details: dict[str, Any]) -> Found:
    year = item.released_at[:4]
    return Found(
        ref=item.id,
        link=_link(item),
        name=item.name[:500],
        year=int(year) if re.fullmatch(r"[0-9]{4}", year) else None,
        barcodes=[],
        details=details,
        image=item.image,
    )


class Scryfall:
    """The provider for any category whose things are Scryfall printings."""

    vendor = SCRYFALL

    def __init__(self, to_details: Callable[[Card], dict[str, Any]]) -> None:
        self._to_details = to_details

    def search(self, access: Access, by: str, text: str) -> Results:
        if by == "set_number":
            parts = [part for part in re.split(r"[\s/]+", text) if part]
            if len(parts) != 2:
                raise BadQuery("Type the set and the number, such as isd 51")
            try:
                return Results([_candidate(printing(access, parts[0], parts[1]))])
            except NotFound:
                return Results([])
        if by != "text":
            raise BadQuery("Scryfall cannot be searched that way")
        key = f"search:{text}"
        stored = access.cache.get(SCRYFALL, key)
        if stored is not None:
            candidates = [Candidate(**item) for item in stored["candidates"]]
            return Results(candidates, stored["more"])
        try:
            reply = access.web.get_json(
                SCRYFALL,
                f"{API}/cards/search",
                {"q": text, "unique": "prints", "order": "released"},
            )
        except NotFound:
            return Results([])
        listed = _parsed(_List, reply)
        cards = [_card(item) for item in listed.data]
        _keep(access, cards)
        results = Results([_candidate(item) for item in cards], listed.has_more)
        access.cache.put_many(SCRYFALL, {key: asdict(results)})
        return results

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        item = card(access, ref, fresh)
        return found(item, self._to_details(item))


class CardCover:
    """The front picture of one printing."""

    key = "scryfall"
    batch = 1

    def pictures(self, access: Access, ref: str, also: Sequence[str]) -> Iterator[CoverPicture]:
        item = card(access, ref)
        if item.image is None:
            raise NotFound("Scryfall has no picture of that card")
        yield CoverPicture(access.web.get_image(SCRYFALL, item.image))

    def forget(self, access: Access, ref: str) -> None:
        """Nothing: what is kept about a card is a day old at most."""
