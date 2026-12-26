"""Magic cards. One title is one printing."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import StringConstraints

from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LookupSpec,
    SortSpec,
    ViewSpec,
)

Colour = Literal["W", "U", "B", "R", "G"]
Finish = Literal["nonfoil", "foil", "etched"]
Condition = Literal["M", "NM", "LP", "MP", "HP", "DMG"]
Required = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class Face(Details):
    name: str | None = None
    mana_cost: str | None = None
    type_line: str | None = None


class TitleDetails(Details):
    set_code: Annotated[str, StringConstraints(strip_whitespace=True, to_lower=True, min_length=1)]
    set_name: str | None = None
    # Text: collector numbers can hold letters and symbols.
    collector_number: Required
    rarity: str | None = None
    mana_cost: str | None = None
    type_line: str | None = None
    colours: list[Colour] | None = None
    faces: list[Face] | None = None
    scryfall_id: UUID | None = None


class CopyDetails(Details):
    finish: Finish
    language: Required = "en"
    condition: Condition | None = None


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
    label="Magic cards",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=True,
    barcodes=BarcodePolicy.NONE,
    lookups=(LookupSpec("scryfall", "Scryfall", ("text", "set_number")),),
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
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
