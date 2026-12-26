"""An invented category, used only to prove the contract."""

from bowershelf.categories.contract import (
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LookupSpec,
    SortSpec,
    ViewSpec,
)


class TitleDetails(Details):
    country: str
    face_value: str | None = None


class CopyDetails(Details):
    mint: str | None = None


_TITLE = ("name", "country", "face_value", "year", "barcodes")
_COPY = ("owner", "quantity", "mint", "notes")

CATEGORY = Category(
    key="stamps",
    label="Stamps",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=True,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(LookupSpec("catalogue", "Catalogue", ("text",)),),
    filters=(FilterSpec("country", "Country", "title", "country"),),
    sorts=(SortSpec("face_value", "Face value", "face_value"),),
    views=ViewSpec(
        list_fields=("name", "country"),
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
