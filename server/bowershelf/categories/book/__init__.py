"""Books."""

from typing import Annotated, Any, Literal

from pydantic import AfterValidator, Field, StringConstraints

from bowershelf.categories.book.isbn import isbn13
from bowershelf.categories.book.openlibrary import OPEN_LIBRARY, EditionCover, OpenLibrary
from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LookupSpec,
    PickSpec,
    PlaySpec,
    SortSpec,
    Text,
    ViewSpec,
)
from bowershelf.categories.dates import PartialDate
from bowershelf.lookups.contract import CoverRef

Texts = Annotated[list[Text], Field(max_length=100)]
Isbn = Annotated[str, StringConstraints(max_length=20), AfterValidator(isbn13)]
Condition = Literal["new", "fine", "very_good", "good", "fair", "poor"]
YesNo = Literal["yes", "no"]


class TitleDetails(Details):
    authors: Texts | None = None
    publisher: Text | None = None
    format: Text | None = None
    language: Text | None = None
    series: Text | None = None
    series_number: Text | None = None
    isbn: Isbn | None = None
    pages: int | None = Field(None, ge=1, le=100_000)
    publish_date: PartialDate | None = None
    open_library_id: str | None = Field(None, pattern=r"^OL[0-9]{1,12}M$")


class CopyDetails(Details):
    condition: Condition | None = None
    signed: YesNo | None = None


def _ref(details: dict[str, Any]) -> str | None:
    ref = details.get("open_library_id")
    return ref if isinstance(ref, str) and ref else None


def _cover(details: dict[str, Any]) -> CoverRef | None:
    ref = _ref(details)
    return None if ref is None else CoverRef(EditionCover(), ref)


def _identities(details: dict[str, Any]) -> tuple[str, ...]:
    isbn = details.get("isbn")
    return (f"isbn:{isbn}",) if isbn else ()


_SUMMARY = ("name", "authors", "year", "format")
_TITLE = (
    "name",
    "authors",
    "year",
    "publisher",
    "format",
    "language",
    "series",
    "series_number",
    "isbn",
    "pages",
    "publish_date",
    "open_library_id",
    "barcodes",
)
_COPY = (
    "owner",
    "condition",
    "signed",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="book",
    label="Books",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=False,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(
        LookupSpec(
            "openlibrary",
            "Open Library",
            ("isbn", "text"),
            provider=OpenLibrary(),
            ref=_ref,
            scans=("978", "979"),
        ),
    ),
    vendors=(OPEN_LIBRARY,),
    cover=_cover,
    cover_setting=OPEN_LIBRARY.key,
    identities=_identities,
    filters=(
        FilterSpec("author", "Author", "title", "authors"),
        FilterSpec("publisher", "Publisher", "title", "publisher"),
        FilterSpec("language", "Language", "title", "language"),
        FilterSpec("format", "Format", "title", "format"),
        FilterSpec("series", "Series", "title", "series"),
        FilterSpec("condition", "Condition", "copy", "condition"),
        FilterSpec("signed", "Signed", "copy", "signed"),
    ),
    pick=PickSpec(("author", "format", "series")),
    sorts=(
        SortSpec("author", "Author", "authors[0]"),
        SortSpec("series", "Series", "series"),
        SortSpec("publisher", "Publisher", "publisher"),
    ),
    people=("authors",),
    column_names={
        "isbn": "ISBN",
        "open_library_id": "Open Library ID",
    },
    plays=PlaySpec("Finished reading", "Last read", ("read", "reads")),
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
