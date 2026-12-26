"""Vinyl records."""

from datetime import date
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LookupSpec,
    SortSpec,
    ViewSpec,
)

# Goldmine grades.
Grade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P"]
SleeveGrade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P", "generic"]

# YYYY, YYYY-MM or YYYY-MM-DD.
PartialDate = Annotated[
    str,
    StringConstraints(pattern=r"^[0-9]{4}(-(0[1-9]|1[0-2])(-(0[1-9]|[12][0-9]|3[01]))?)?$"),
]


class Track(Details):
    position: str | None = None
    title: str | None = None
    duration: str | None = None


class TitleDetails(Details):
    artists: list[str] | None = None
    label: str | None = None
    catalogue_number: str | None = None
    country: str | None = None
    release_date: PartialDate | None = None
    format_text: str | None = None
    discs: int | None = Field(None, ge=1)
    size: str | None = None
    speed: str | None = None
    colour: str | None = None
    genres: list[str] | None = None
    styles: list[str] | None = None
    track_list: list[Track] | None = None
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
    lookups=(LookupSpec("discogs", "Discogs", ("barcode", "text", "release_url")),),
    filters=(
        FilterSpec("genre", "Genre", "title", "genres"),
        FilterSpec("style", "Style", "title", "styles"),
        FilterSpec("label", "Label", "title", "label"),
        FilterSpec("media_condition", "Media condition", "copy", "media_condition"),
        FilterSpec("sleeve_condition", "Sleeve condition", "copy", "sleeve_condition"),
    ),
    sorts=(SortSpec("artist", "Artist", "artists[0]"), SortSpec("label", "Label", "label")),
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
