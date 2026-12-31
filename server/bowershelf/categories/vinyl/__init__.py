"""Vinyl records."""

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
from bowershelf.categories.vinyl import lookup


class TitleDetails(ReleaseDetails):
    size: Text | None = None
    speed: Text | None = None
    colour: Text | None = None


class CopyDetails(Details):
    media_condition: Grade | None = None
    sleeve_condition: SleeveGrade | None = None
    matrix_runout: Text | None = None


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
    "matrix_runout",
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
    lookups=(releases.discogs_lookup(lookup.FORMAT, (lookup.FORMAT,), lookup.details),),
    vendors=releases.VENDORS,
    cover=releases.cover,
    cover_route=2,  # since 1.2.0 the album's cover is taken when the pressing has none
    identities=releases.identities,
    filters=(
        FilterSpec("genre", "Genre", "title", "genres"),
        FilterSpec("style", "Style", "title", "styles"),
        FilterSpec("label", "Label", "title", "label"),
        FilterSpec("media_condition", "Media condition", "copy", "media_condition"),
        FilterSpec("sleeve_condition", "Sleeve condition", "copy", "sleeve_condition"),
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
