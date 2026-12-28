"""Magic: The Gathering cards. One title is one printing."""

from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, StringConstraints

from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    ImportSpec,
    LookupSpec,
    SortSpec,
    Text,
    ViewSpec,
)
from bowershelf.categories.magic import lookup, moxfield
from bowershelf.lookups.contract import CoverRef
from bowershelf.lookups.scryfall import SCRYFALL, CardCover, Scryfall

Colour = Literal["W", "U", "B", "R", "G"]
Finish = Literal["nonfoil", "foil", "etched"]
Condition = Literal["M", "NM", "LP", "MP", "HP", "DMG"]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class Face(Details):
    name: Text | None = None
    mana_cost: Text | None = None
    type_line: Text | None = None


class TitleDetails(Details):
    set_code: Annotated[
        str,
        StringConstraints(strip_whitespace=True, to_lower=True, min_length=1, max_length=500),
    ]
    set_name: Text | None = None
    # Text: collector numbers can hold letters and symbols.
    collector_number: Required
    rarity: Text | None = None
    mana_cost: Text | None = None
    type_line: Text | None = None
    colours: Annotated[list[Colour], Field(max_length=100)] | None = None
    faces: Annotated[list[Face], Field(max_length=10)] | None = None
    scryfall_id: UUID | None = None


class CopyDetails(Details):
    finish: Finish
    language: Required = "en"
    condition: Condition | None = None


def _scryfall_ref(details: dict[str, Any]) -> str | None:
    card_id = details.get("scryfall_id")
    return card_id if isinstance(card_id, str) else None


def _cover(details: dict[str, Any]) -> CoverRef | None:
    card_id = _scryfall_ref(details)
    return None if card_id is None else CoverRef(CardCover(), card_id)


_SUMMARY = ("name", "set_code", "collector_number", "rarity")
_TITLE = (
    "name",
    "set_code",
    "set_name",
    "collector_number",
    "year",
    "rarity",
    "mana_cost",
    "type_line",
    "colours",
    "faces",
    "scryfall_id",
)
_COPY = (
    "owner",
    "quantity",
    "finish",
    "language",
    "condition",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="magic",
    label="MTG",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=True,
    barcodes=BarcodePolicy.NONE,
    lookups=(
        LookupSpec(
            "scryfall",
            "Scryfall",
            ("text", "set_number"),
            provider=Scryfall(lookup.details),
            ref=_scryfall_ref,
        ),
    ),
    vendors=(SCRYFALL,),
    cover=_cover,
    identities=moxfield.identities,
    imports=(
        ImportSpec(
            "moxfield",
            "Moxfield CSV",
            "In Moxfield, open your collection and export it as CSV",
            moxfield.read,
            moxfield.match,
            moxfield.identities,
        ),
    ),
    filters=(
        FilterSpec("set", "Set", "title", "set_code"),
        FilterSpec("rarity", "Rarity", "title", "rarity"),
        FilterSpec("colour", "Colour", "title", "colours"),
        FilterSpec("finish", "Finish", "copy", "finish"),
        FilterSpec("language", "Language", "copy", "language"),
        FilterSpec("condition", "Condition", "copy", "condition"),
    ),
    sorts=(
        SortSpec("set", "Set", "set_code"),
        SortSpec("collector_number", "Collector number", "collector_number"),
    ),
    column_names={
        "set_name": "Set",
        "type_line": "Type",
        "scryfall_id": "Scryfall ID",
    },
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
