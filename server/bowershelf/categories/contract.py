"""What a category module provides. Core code knows categories only through this."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated, Any, Literal, Protocol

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
    # "spans": `path` is at most the number asked for and `upper` at least it.
    # "at_most": `path` is at most it. Both are for title fields that are whole numbers.
    match: Literal["equals", "spans", "at_most"] = "equals"
    upper: str = ""


@dataclass(frozen=True)
class PickSpec:
    """How a random title of this category can be asked for."""

    filters: tuple[str, ...]  # keys of its filters that the page has a control for
    leaves_out: str = ""  # a title detail: whatever has it is never picked


@dataclass(frozen=True)
class PlaySpec:
    """That a title of this type can be played or read through, and in what words."""

    button: str  # "Played", "Finished reading"
    last: str = "Last played"
    times: tuple[str, str] = ("play", "plays")  # one, and several


@dataclass(frozen=True)
class StatusSpec:
    """One thing a person can say about where they are with a title."""

    key: str
    label: str
    meaning: str
    unplayed: bool = False  # says that it was not played yet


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
    wants: tuple[str, ...] = ()  # what ``match`` needs; an account's: the service's id first
    minutes: int | None = None  # how long it was played, where an account says
    last_played: int | None = None  # and when, in Unix seconds
    # Added to a title only when the import creates it.
    title_details: dict[str, Any] = field(default_factory=dict)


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
class Listing:
    """One reply about an account's collection."""

    rows: list[ImportRow]
    sent: int  # how many entries came, before any was left out
    said: int | None = None  # how many the service says there are
    unread: int = 0  # entries whose id or kind could not be understood


@dataclass(frozen=True)
class Collected:
    """An account's whole collection, put together from its replies."""

    rows: list[ImportRow]  # lines numbered from 1
    notes: tuple[str, ...] = ()
    # Starts of ``like_key`` whose absence says nothing. "" means all of them.
    doubtful: tuple[str, ...] = ()
    # Notes said only when something with that start of ``like_key`` was imported before.
    absent: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Several:
    """The things one row could be, for a person to choose between."""

    options: tuple[Found, ...]


@dataclass(frozen=True)
class LibrarySpec:
    """An account that lists what somebody has, with their playing of it: their own copies,
    matched by the service's id, imported again and again.
    """

    source: str  # goes into playtimes.source
    id_field: str  # the title detail for the service's id
    title_details: Mapping[str, Any]  # every title from it
    copy_details: Mapping[str, Any]  # every copy from it
    # By name and what was found: whether it is listed apart, unticked.
    apart: Callable[[str, Found | None], bool]
    # By a title's details: whether it could be one of the library's, as a PC game is Steam's.
    fits: Callable[[Mapping[str, Any]], bool]
    # The title detail that says it is known what a title is: nothing is looked up for it.
    matched_field: str


@dataclass(frozen=True)
class AccountImport:
    """A collection kept by a service, asked for by the name of an account."""

    key: str
    label: str
    hint: str
    vendor: Vendor
    account_label: str
    parts: tuple[str, ...]  # the questions that make up the collection
    # One call. ``Queued``: ask again later.
    ask: Callable[[Access, str, str], Listing]  # access, account, part
    join: Callable[[Mapping[str, Listing]], Collected]
    batch: int  # the most ids for one call of ``fetch``
    cached: Callable[[Access, Sequence[str]], Mapping[str, Found | Several]]  # no call
    # One call, or a few; what is not there is left out.
    fetch: Callable[[Access, Sequence[str]], Mapping[str, Found | Several]]
    identities: Callable[[dict[str, Any]], tuple[str, ...]]
    most: int = 2000  # rows
    messages: Mapping[str, str] = field(default_factory=dict)  # its own words, by code
    details_vendor: Vendor | None = None  # who ``fetch`` asks, where that is another
    statement: tuple[str, ...] = ()  # what a person is told before it starts
    only_with_key: bool = False  # offered only where its service has its key
    library: LibrarySpec | None = None


class Importer(Protocol):
    """What comparing with earlier imports needs to know about where rows came from."""

    @property
    def key(self) -> str: ...

    @property
    def identities(self) -> Callable[[dict[str, Any]], tuple[str, ...]]: ...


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
    # The word in BOWERSHELF_STORE_COVERS that lets its covers be stored. "": they always are.
    cover_setting: str = ""
    covers_on: bool = True  # set by Registry.storing, not by a module
    # Raise it when covers can be found in a new way: see Covers.catch_up.
    cover_route: int = 1
    imports: tuple[ImportSpec, ...] = ()
    accounts: tuple[AccountImport, ...] = ()  # collections asked for by name
    # What makes two titles the same, going by their details. See duplicates.py.
    identities: Callable[[dict[str, Any]], tuple[str, ...]] | None = None
    # Names of export columns, where the field's key with spaces is not good enough.
    column_names: Mapping[str, str] = field(default_factory=dict)
    pick: PickSpec | None = None  # None: there is no picking one at random
    plays: PlaySpec | None = None  # None: there is nothing to play
    statuses: tuple[StatusSpec, ...] = ()
    no_place: str = ""  # a copy detail that means the copy is nowhere, as a download is
    # An app key reads the titles of this type and records their plays. One type has it.
    for_apps: bool = False

    @property
    def stores_covers(self) -> bool:
        return self.cover is not None and self.covers_on
