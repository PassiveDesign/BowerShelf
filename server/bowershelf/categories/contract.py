"""What a category module provides. Core code knows categories only through this."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from bowershelf.lookups.contract import (
    Access,
    Candidate,
    Comparison,
    CoverRef,
    Found,
    Provider,
    ShopTitles,
    Vendor,
)

# Any text a person can type into a detail. Every string in a category needs a limit.
Text = Annotated[str, StringConstraints(max_length=500)]


class Details(BaseModel):
    """Base for a category's title and copy details. Unknown keys are refused."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BarcodePolicy(StrEnum):
    PRODUCT = "product"
    NONE = "none"


@dataclass(frozen=True)
class LookupSpec:
    """A way of looking something up, and who answers it."""

    key: str
    label: str
    inputs: tuple[str, ...]
    provider: Provider | None = None
    ref: Callable[[dict[str, Any]], str | None] | None = None  # the vendor's id, from details
    # What tells the candidates apart, one at a time.
    compare: Callable[[Access, str], Comparison] | None = None
    # Scanned codes to ask about: None for never, () for any, or the prefixes it alone answers.
    scans: tuple[str, ...] | None = None
    claims: Callable[[Candidate], bool] | None = None  # whether a scanned find belongs here
    shop: ShopTitles | None = None  # gives the words to search for when codes are not known
    # Whether a shop's category for a thing is this one's.
    shop_claims: Callable[[str], bool] | None = None


@dataclass(frozen=True)
class FilterSpec:
    key: str
    label: str
    scope: Literal["title", "copy"]
    path: str  # a field of the details model for that scope


@dataclass(frozen=True)
class SortSpec:
    key: str
    label: str
    path: str  # a field of the title details; ``name[0]`` sorts a list by its first entry


@dataclass(frozen=True)
class ViewSpec:
    list_fields: tuple[str, ...]
    detail_fields: tuple[str, ...]
    copy_fields: tuple[str, ...]
    form_fields: tuple[str, ...]


@dataclass(frozen=True)
class ImportRow:
    """One row of an imported file. With a ``problem``, the rest is empty."""

    line: int  # 1 is the first row under the header
    cells: dict[str, str]  # as in the file
    problem: str = ""  # why it cannot be used
    name: str = ""  # for showing
    detail: str = ""  # for showing
    row_key: str = ""  # the same row in a later file; includes the price
    like_key: str = ""  # the same without the price
    quantity: int = 0
    price_cents: int | None = None
    copy_details: dict[str, Any] = field(default_factory=dict)
    notes: str | None = None
    wants: tuple[str, ...] = ()  # what ``match`` needs


@dataclass(frozen=True)
class ImportSpec:
    """A file from elsewhere that can be brought in."""

    key: str
    label: str
    hint: str
    read: Callable[[str], list[ImportRow]]  # BadQuery: not such a file
    # By line: what was found, or in words why not.
    match: Callable[[Access, list[ImportRow]], dict[int, Found | str]]
    identities: Callable[[dict[str, Any]], tuple[str, ...]]  # what makes two titles the same


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    details_version: int
    title_details: type[Details]
    copy_details: type[Details]
    allows_stacks: bool
    barcodes: BarcodePolicy
    lookups: tuple[LookupSpec, ...]
    filters: tuple[FilterSpec, ...]
    sorts: tuple[SortSpec, ...]
    views: ViewSpec
    people: tuple[str, ...] = ()  # title details that name creators, for search
    vendors: tuple[Vendor, ...] = ()  # the outside services it uses
    # Where a title's cover can be fetched from, going by its details.
    cover: Callable[[dict[str, Any]], CoverRef | None] | None = None
    imports: tuple[ImportSpec, ...] = ()
    # What makes two titles the same, going by their details. See duplicates.py.
    identities: Callable[[dict[str, Any]], tuple[str, ...]] | None = None
    # Names of export columns, where the field's key with spaces is not good enough.
    column_names: Mapping[str, str] = field(default_factory=dict)
