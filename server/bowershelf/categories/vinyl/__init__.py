"""Vinyl records."""

from datetime import date
from typing import Annotated, Any, Literal

from pydantic import Field, StringConstraints, field_validator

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
from bowershelf.categories.vinyl import lookup
from bowershelf.lookups.contract import CoverRef
from bowershelf.lookups.coverart import COVER_ART, MUSICBRAINZ, ReleaseCover
from bowershelf.lookups.discogs import DISCOGS, Discogs

# Goldmine grades.
Grade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P"]
SleeveGrade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P", "generic"]

# YYYY, YYYY-MM or YYYY-MM-DD.
PartialDate = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9]{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?)?$"),
]


Texts = Annotated[list[Text], Field(max_length=100)]


class Track(Details):
    position: Text | None = None
    title: Text | None = None
    duration: Text | None = None


class TitleDetails(Details):
    artists: Texts | None = None
    label: Text | None = None
    catalogue_number: Text | None = None
    country: Text | None = None
    release_date: PartialDate | None = None
    format_text: Text | None = None
    discs: int | None = Field(None, ge=1)
    size: Text | None = None
    speed: Text | None = None
    colour: Text | None = None
    genres: Texts | None = None
    styles: Texts | None = None
    track_list: Annotated[list[Track], Field(max_length=500)] | None = None
    discogs_id: int | None = Field(None, gt=0)

    @field_validator("release_date")
    @classmethod
    def _real_date(cls, value: str | None) -> str | None:
        if value is not None and len(value) == 10:
            date.fromisoformat(value)
        return value


class CopyDetails(Details):
    media_condition: Grade | None = None
    sleeve_condition: SleeveGrade | None = None


def _discogs_ref(details: dict[str, Any]) -> str | None:
    number = details.get("discogs_id")
    return str(number) if isinstance(number, int) else None


def _identities(details: dict[str, Any]) -> tuple[str, ...]:
    number = _discogs_ref(details)
    return () if number is None else (f"discogs:{number}",)


def _cover(details: dict[str, Any]) -> CoverRef | None:
    # Never the Discogs picture: its terms do not allow keeping it.
    number = _discogs_ref(details)
    return None if number is None else CoverRef(ReleaseCover(), number)


_SUMMARY = ("name", "artists", "year", "format_text")
_TITLE = (
    "name",
    "artists",
    "year",
    "label",
    "catalogue_number",
    "country",
    "release_date",
    "format_text",
    "discs",
    "size",
    "speed",
    "colour",
    "genres",
    "styles",
    "track_list",
    "discogs_id",
    "barcodes",
)
_COPY = (
    "owner",
    "media_condition",
    "sleeve_condition",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="vinyl",
    label="Vinyl",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=False,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(
        LookupSpec(
            "discogs",
            "Discogs",
            ("barcode", "text", "release_url"),
            provider=Discogs(lookup.FORMAT, lookup.details),
            ref=_discogs_ref,
        ),
    ),
    vendors=(DISCOGS, MUSICBRAINZ, COVER_ART),
    cover=_cover,
    identities=_identities,
    filters=(
        FilterSpec("genre", "Genre", "title", "genres"),
        FilterSpec("style", "Style", "title", "styles"),
        FilterSpec("label", "Label", "title", "label"),
        FilterSpec("media_condition", "Media condition", "copy", "media_condition"),
        FilterSpec("sleeve_condition", "Sleeve condition", "copy", "sleeve_condition"),
    ),
    sorts=(SortSpec("artist", "Artist", "artists[0]"), SortSpec("label", "Label", "label")),
    people=("artists",),
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
