"""Video games."""

from typing import Annotated, Any, Literal

from pydantic import Field

from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LookupSpec,
    SortSpec,
    Text,
    ViewSpec,
)
from bowershelf.categories.dates import PartialDate
from bowershelf.categories.video_game.igdb import IGDB, Igdb
from bowershelf.lookups.upcitemdb import TITLES, UPCITEMDB
from bowershelf.search import fold

Texts = Annotated[list[Text], Field(max_length=100)]
Completeness = Literal["loose", "boxed", "complete", "sealed"]
Condition = Literal["new", "very_good", "good", "acceptable", "poor"]


class TitleDetails(Details):
    platform: Text | None = None
    region: Text | None = None
    developer: Text | None = None
    publisher: Text | None = None
    release_date: PartialDate | None = None
    genres: Texts | None = None
    igdb_id: int | None = Field(None, gt=0)


class CopyDetails(Details):
    completeness: Completeness | None = None
    condition: Condition | None = None


def _ref(details: dict[str, Any]) -> str | None:
    number = details.get("igdb_id")
    return str(number) if isinstance(number, int) else None


def _identities(details: dict[str, Any]) -> tuple[str, ...]:
    # The same game on two platforms is two different things.
    number, platform = _ref(details), fold(str(details.get("platform") or "")).strip()
    return (f"igdb:{number}:{platform}",) if number and platform else ()


_SUMMARY = ("name", "platform", "year", "region")
_TITLE = (
    "name",
    "platform",
    "year",
    "region",
    "developer",
    "publisher",
    "release_date",
    "genres",
    "igdb_id",
    "barcodes",
)
_COPY = (
    "owner",
    "completeness",
    "condition",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="video_game",
    label="Video games",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=False,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(LookupSpec("igdb", "IGDB", ("text",), provider=Igdb(), ref=_ref, shop=TITLES),),
    vendors=(IGDB, UPCITEMDB),
    identities=_identities,
    filters=(
        FilterSpec("platform", "Platform", "title", "platform"),
        FilterSpec("region", "Region", "title", "region"),
        FilterSpec("genre", "Genre", "title", "genres"),
        FilterSpec("developer", "Developer", "title", "developer"),
        FilterSpec("completeness", "Completeness", "copy", "completeness"),
        FilterSpec("condition", "Condition", "copy", "condition"),
    ),
    sorts=(
        SortSpec("platform", "Platform", "platform"),
        SortSpec("developer", "Developer", "developer"),
    ),
    people=("developer",),
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
