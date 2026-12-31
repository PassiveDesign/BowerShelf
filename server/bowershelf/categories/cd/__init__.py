"""Compact discs."""

from typing import Any

from bowershelf.categories import releases
from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    PickSpec,
    PlaySpec,
    SortSpec,
    Text,
    ViewSpec,
)
from bowershelf.categories.releases import Grade, ReleaseDetails, SleeveGrade
from bowershelf.lookups.discogs import Release

FORMATS = ("CD", "CDr")


class CopyDetails(Details):
    media_condition: Grade | None = None
    case_condition: SleeveGrade | None = None
    matrix_runout: Text | None = None


def _details(release: Release) -> dict[str, Any]:
    return releases.release_details(release, FORMATS)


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
    "genres",
    "styles",
    "track_list",
    "discogs_id",
    "barcodes",
)
_COPY = (
    "owner",
    "media_condition",
    "case_condition",
    "matrix_runout",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="cd",
    label="CDs",
    details_version=1,
    title_details=ReleaseDetails,
    copy_details=CopyDetails,
    allows_stacks=False,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(releases.discogs_lookup(FORMATS[0], FORMATS, _details),),
    vendors=releases.VENDORS,
    cover=releases.cover,
    cover_route=2,  # since 1.2.0 the album's cover is taken when the pressing has none
    identities=releases.identities,
    filters=(
        FilterSpec("genre", "Genre", "title", "genres"),
        FilterSpec("style", "Style", "title", "styles"),
        FilterSpec("label", "Label", "title", "label"),
        FilterSpec("media_condition", "Media condition", "copy", "media_condition"),
        FilterSpec("case_condition", "Case condition", "copy", "case_condition"),
    ),
    pick=PickSpec(("genre", "style")),
    sorts=(SortSpec("artist", "Artist", "artists[0]"), SortSpec("label", "Label", "label")),
    people=("artists",),
    column_names={
        "format_text": "Format",
        "discogs_id": "Discogs ID",
        "matrix_runout": "Matrix / runout",
    },
    plays=PlaySpec("Played"),
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
