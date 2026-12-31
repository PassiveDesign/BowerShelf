"""What a lookup service is, as the core sees it. Services belong to category modules."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Protocol

if TYPE_CHECKING:
    from bowershelf.lookups.cache import Cache
    from bowershelf.lookups.http import Web


class LookupProblem(Exception):
    """A lookup did not work. The message is safe to show."""


class NotConfigured(LookupProblem):
    """A key is missing. The message names the variable."""


class BadQuery(LookupProblem):
    """What was asked for cannot be looked up."""


class NotFound(LookupProblem):
    """The service has nothing like that."""


class Refused(LookupProblem):
    """The service said 401 or 403."""


class Busy(LookupProblem):
    """The service said 429 or 503, or is still being left alone after saying so."""

    def __init__(self, message: str, seconds: int) -> None:
        super().__init__(message)
        self.seconds = seconds


class UsedUp(Busy):
    """The service allows no more calls until its count starts again."""


class NoAccount(LookupProblem):
    """The service does not know that account."""


class Hidden(LookupProblem):
    """The service would not show that account's collection."""


class Failed(LookupProblem):
    """Anything else."""


class Unreadable(Failed):
    """A reply came and cannot be used."""


class Unreachable(Failed):
    """The service could not be reached, did not answer in time, or had trouble of its own."""

    def __init__(self, message: str, vendor: "Vendor") -> None:
        super().__init__(message)
        self.vendor = vendor


class Trouble(Unreachable):
    """The service answered that something went wrong on its side."""


class Queued(LookupProblem):
    """The service has taken the question and has no answer yet."""


@dataclass(frozen=True)
class Vendor:
    key: str
    label: str
    hosts: Mapping[str, float]  # host, or ".suffix" -> seconds between calls
    probe: Callable[["Web"], None]  # one call, for "does it work"
    needs: tuple[str, ...] = ()  # environment variables
    image_hosts: tuple[str, ...] = ()  # hosts a browser may load images from
    cache_seconds: int = 86_400
    notice: str = ""  # words the vendor requires
    contact_in_agent: bool = False
    first_wait: int = 30  # seconds to leave it alone the first time it says to
    # Statuses that mean something else here: "busy" or "refused".
    statuses: Mapping[int, str] = field(default_factory=dict)
    # Headers that say how many calls are left, and when the count starts again (Unix time).
    remaining_header: str = ""
    reset_header: str = ""
    page: str = ""  # its web site, for the About page
    cover_probe: Callable[["Web"], bytes] | None = None  # one public picture
    pictures_only_kept: bool = False  # its pictures may be shown only where they are stored


@dataclass(frozen=True)
class Candidate:
    ref: str
    name: str
    detail: str
    link: str
    image: str | None = None
    formats: list[str] = field(default_factory=list)  # the vendor's names for what it is


@dataclass(frozen=True)
class Code:
    text: str
    where: str = ""  # the side, as the vendor describes it
    kind: str = ""  # the vendor's name for this kind of code


@dataclass(frozen=True)
class Comparison:
    """What tells one candidate from another. Plain text, never saved with a title."""

    ref: str
    year: int | None
    date: str  # YYYY, YYYY-MM, YYYY-MM-DD or ""
    country: str
    format: str
    companies: list[tuple[str, str]]  # role, name
    codes: list[Code]
    notes: str


@dataclass(frozen=True)
class Results:
    candidates: list[Candidate]
    more: bool = False


@dataclass(frozen=True)
class Found:
    ref: str
    link: str
    name: str
    year: int | None
    barcodes: list[str]
    details: dict[str, Any]
    image: str | None = None
    picture: str | None = None  # the best picture to keep, if one may be
    extra: bool = False  # an add-on, pack, mod or update of something else


@dataclass(frozen=True)
class Access:
    """What a provider is given: the way out, and what it has already been told."""

    web: "Web"
    cache: "Cache"


class Provider(Protocol):
    @property
    def vendor(self) -> Vendor | None:
        """``None`` for a provider that needs no service."""
        ...

    def search(self, access: Access, by: str, text: str) -> Results: ...

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found: ...


@dataclass(frozen=True)
class ShopFind:
    """What a shop says about a code. An empty title means it has none."""

    title: str = ""
    category: str = ""  # the shop's own words for what kind of thing it is


class ShopTitles(Protocol):
    """Says what a shop calls the thing with this code, to search for by name."""

    @property
    def vendor(self) -> Vendor: ...

    def find(self, access: Access, code: str) -> ShopFind:
        """One call at most."""
        ...


@dataclass(frozen=True)
class CoverPicture:
    data: bytes
    album: bool = False  # of the album, not of this very release


class CoverSource(Protocol):
    @property
    def key(self) -> str: ...

    @property
    def batch(self) -> int:
        """How many refs one call can ask about. 1: no more than its own."""
        ...

    def pictures(self, access: Access, ref: str, also: Sequence[str]) -> Iterator[CoverPicture]:
        """Best first; the first that can be read is kept.

        None at all, or ``NotFound``: there is none.
        ``also``: other refs that wait for a cover, which may be asked about in the same call.
        """
        ...

    def forget(self, access: Access, ref: str) -> None:
        """Drop kept answers, so that the next look starts from the beginning."""
        ...


@dataclass(frozen=True)
class CoverRef:
    source: CoverSource
    ref: str
