"""Open Library: books by ISBN or by name.

One ISBN can be two editions, so every edition found is offered and none is picked.
"""

import re
from collections.abc import Iterator, Sequence
from dataclasses import asdict
from datetime import date
from typing import Any

from bowershelf.categories.book.isbn import isbn13
from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Candidate,
    CoverPicture,
    Failed,
    Found,
    NotFound,
    Results,
    Vendor,
)
from bowershelf.lookups.http import Web, image_address

API = "https://openlibrary.org"
_PROBE_ISBN = "9780261103573"
_PROBE_COVER = "https://covers.openlibrary.org/b/id/240727-L.jpg?default=false"
_MOST = 50
_PER_ISBN = 20
_TEXT = 500
_LIST = 100
_EDITION = re.compile(r"OL[0-9]{1,12}M")
# Every field wanted is named with no value, which is how this asks for it.
_FIELDS = (
    "title",
    "publishers",
    "publish_date",
    "physical_format",
    "number_of_pages",
    "covers",
    "languages",
)
_SEARCH_FIELDS = (
    "key,title,author_name,editions,editions.key,editions.title,editions.publisher,"
    "editions.publish_date"
)
_LANGUAGES = {
    "eng": "English",
    "fre": "French",
    "ger": "German",
    "spa": "Spanish",
    "ita": "Italian",
    "jpn": "Japanese",
    "chi": "Chinese",
    "rus": "Russian",
    "por": "Portuguese",
    "dut": "Dutch",
}
_MONTHS = {
    name: number
    for number, name in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        start=1,
    )
}
_NUMBERED = re.compile(r"(.*?)\s*\(([^()]{1,20})\)")


def _get(web: Web, path: str, params: dict[str, str | int]) -> object:
    return web.get_json(OPEN_LIBRARY, f"{API}{path}", params)


def _probe(web: Web) -> None:
    _get(web, "/query.json", {"type": "/type/edition", "isbn_13": _PROBE_ISBN, "limit": 1})


def _probe_cover(web: Web) -> bytes:
    return web.get_image(OPEN_LIBRARY, _PROBE_COVER)


OPEN_LIBRARY = Vendor(
    key="openlibrary",
    label="Open Library",
    # A stored cover is asked for at covers.openlibrary.org, which passes it on to the archive.
    hosts={
        "openlibrary.org": 1.0,
        "covers.openlibrary.org": 1.0,
        "archive.org": 1.0,
        ".archive.org": 1.0,
    },
    probe=_probe,
    cover_probe=_probe_cover,
    # A cover may be passed on to one of the archive's own hosts.
    image_hosts=("covers.openlibrary.org", "archive.org", "*.archive.org"),
    notice="Book data from Open Library.",
    contact_in_agent=True,
    page="https://openlibrary.org/",
)


def _text(value: object) -> str:
    return value.strip()[:_TEXT] if isinstance(value, str) else ""


def _items(value: object) -> list[Any]:
    return value[:_LIST] if isinstance(value, list) else []


def _strings(value: object) -> list[str]:
    """Texts from a list, or from one text alone."""
    items = [value] if isinstance(value, str) else _items(value)
    return [text for item in items if (text := _text(item))]


def _first(value: object) -> str:
    return next(iter(_strings(value)), "")


def _edition(key: object) -> str:
    """The id in ``/books/OL1M``, or ""."""
    ref = key.removeprefix("/books/") if isinstance(key, str) else ""
    return ref if _EDITION.fullmatch(ref) else ""


def _whole(value: object, most: int) -> int | None:
    return value if type(value) is int and 0 < value <= most else None


def _cover(covers: object, size: str = "M") -> str | None:
    number = next((c for c in _items(covers) if _whole(c, 10**12)), None)
    return None if number is None else f"https://covers.openlibrary.org/b/id/{number}-{size}.jpg"


def publish_date(text: str) -> str | None:
    """A year, an ISO date or a month in words. Failing those, the one year in the text."""
    text = text.strip()
    words = re.fullmatch(r"([A-Za-z]+) (?:([0-9]{1,2}), )?([0-9]{4})", text)
    if words and (month := _MONTHS.get(words[1].lower())):
        text = f"{words[3]}-{month:02d}" + (f"-{int(words[2]):02d}" if words[2] else "")
    if re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", text):
        try:
            date.fromisoformat((text + "-01-01")[:10])
            return text
        except ValueError:
            pass
    years = re.findall(r"(?<![0-9])(?:1[0-9]|20)[0-9]{2}(?![0-9])", text)
    return years[0] if len(years) == 1 else None


def _candidate(ref: str, name: str, parts: Sequence[object], cover: str | None) -> Candidate:
    return Candidate(
        ref=ref,
        name=name or f"Edition {ref}",
        detail=" \u00b7 ".join(str(part) for part in parts if part),
        link=f"{API}/books/{ref}",
        image=cover,
    )


def _from_edition(edition: object) -> Candidate | None:
    if not isinstance(edition, dict) or not (ref := _edition(edition.get("key"))):
        return None
    pages = _whole(edition.get("number_of_pages"), 100_000)
    return _candidate(
        ref,
        _text(edition.get("title")),
        (
            _first(edition.get("publishers")),
            _text(edition.get("publish_date")),
            _text(edition.get("physical_format")),
            f"{pages} pages" if pages else "",
        ),
        _cover(edition.get("covers")),
    )


def _from_work(work: object) -> Candidate | None:
    """The one edition a search picked for a work."""
    if not isinstance(work, dict):
        return None
    editions = work.get("editions")
    edition = next(iter(_items(editions.get("docs") if isinstance(editions, dict) else None)), None)
    if not isinstance(edition, dict) or not (ref := _edition(edition.get("key"))):
        return None
    return _candidate(
        ref,
        _text(edition.get("title")) or _text(work.get("title")),
        (
            ", ".join(_strings(work.get("author_name"))[:5]),
            _first(edition.get("publisher")),
            _first(edition.get("publish_date")),
        ),
        None,
    )


def _names(value: object) -> list[str]:
    return [name for item in _items(value) if isinstance(item, dict)
            if (name := _text(item.get("name")))]  # fmt: skip


class OpenLibrary:
    vendor = OPEN_LIBRARY

    def search(self, access: Access, by: str, text: str) -> Results:
        if by == "text":
            return self._kept(access, f"text:{text}", lambda: self._by_name(access, text))
        if by not in ("isbn", "scan"):
            raise BadQuery("Open Library cannot be searched that way")
        try:
            code = isbn13(text)
        except ValueError as error:
            raise BadQuery(str(error)) from None
        found = self._kept(access, f"isbn13:{code}", lambda: self._by_isbn(access, "isbn_13", code))
        if found.candidates or by == "scan" or not code.startswith("978"):
            return found
        # A typed ISBN may be filed only under its older form.
        older = code[3:12]
        total = sum(int(digit) * (10 - place) for place, digit in enumerate(older))
        check = -total % 11
        older += "X" if check == 10 else str(check)
        return self._kept(
            access, f"isbn10:{older}", lambda: self._by_isbn(access, "isbn_10", older)
        )

    def _kept(self, access: Access, key: str, ask: Any) -> Results:
        stored = access.cache.get(OPEN_LIBRARY, key)
        if stored is not None:
            return Results([Candidate(**item) for item in stored["candidates"]], stored["more"])
        found: Results = ask()
        access.cache.put_many(OPEN_LIBRARY, {key: asdict(found)})
        return found

    def _by_isbn(self, access: Access, field: str, code: str) -> Results:
        params: dict[str, str | int] = {"type": "/type/edition", field: code}
        params.update(dict.fromkeys(_FIELDS, ""))
        reply = _get(access.web, "/query.json", {**params, "limit": _PER_ISBN})
        if not isinstance(reply, list):
            raise Failed("Open Library sent a reply that cannot be read")
        found = [item for edition in reply if (item := _from_edition(edition))]
        return Results(found[:_PER_ISBN], len(reply) >= _PER_ISBN)

    def _by_name(self, access: Access, text: str) -> Results:
        params: dict[str, str | int] = {"q": text, "fields": _SEARCH_FIELDS, "limit": _MOST}
        reply = _get(access.web, "/search.json", params)
        if not isinstance(reply, dict) or not isinstance(reply.get("docs"), list):
            raise Failed("Open Library sent a reply that cannot be read")
        found = [item for work in reply["docs"] if (item := _from_work(work))]
        total = reply.get("numFound")
        return Results(found[:_MOST], isinstance(total, int) and total > _MOST)

    def _edition_reply(self, access: Access, ref: str, view: str) -> dict[str, Any]:
        params: dict[str, str | int] = {
            "bibkeys": f"OLID:{ref}",
            "format": "json",
            "jscmd": view,
        }
        reply = _get(access.web, "/api/books", params)
        found = reply.get(f"OLID:{ref}") if isinstance(reply, dict) else None
        if not isinstance(found, dict):
            raise NotFound("Open Library has nothing like that")
        return found

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        if not _EDITION.fullmatch(ref):
            raise BadQuery("That is not an Open Library edition")
        key = f"edition:{ref}"
        stored = None if fresh else access.cache.get(OPEN_LIBRARY, key)
        if stored is not None:
            return Found(**stored)
        found = self._read(access, ref)
        access.cache.put_many(OPEN_LIBRARY, {key: asdict(found)})
        return found

    def _read(self, access: Access, ref: str) -> Found:
        details = self._edition_reply(access, ref, "details").get("details")
        if not isinstance(details, dict) or not _text(details.get("title")):
            raise Failed("Open Library sent an edition without a title")
        authors = _names(details.get("authors"))
        if not authors:
            authors = _names(self._edition_reply(access, ref, "data").get("authors"))
        name = ": ".join(
            part for part in (_text(details.get("title")), _text(details.get("subtitle"))) if part
        )[:_TEXT]
        isbn = ""
        for printed in _strings(details.get("isbn_13")) + _strings(details.get("isbn_10")):
            try:
                isbn = isbn13(printed)
                break
            except ValueError:
                continue
        published = publish_date(_text(details.get("publish_date")))
        # Without "default=false" a missing picture is answered with a blank one.
        large = _cover(details.get("covers"), "L")
        series = _first(details.get("series"))
        number = ""
        if numbered := _NUMBERED.fullmatch(series):
            series, number = numbered[1], numbered[2].strip("# ")
        languages = [
            _LANGUAGES.get(code, code)
            for item in _items(details.get("languages"))
            if isinstance(item, dict)
            if (code := _text(item.get("key")).removeprefix("/languages/"))
        ]
        values: dict[str, Any] = {
            "authors": authors,
            "publisher": _first(details.get("publishers")),
            "format": _text(details.get("physical_format")),
            "language": ", ".join(languages)[:_TEXT],
            "series": series,
            "series_number": number,
            "isbn": isbn,
            "pages": _whole(details.get("number_of_pages"), 100_000),
            "publish_date": published,
            "open_library_id": ref,
        }
        return Found(
            ref=ref,
            link=f"{API}/books/{ref}",
            name=name,
            year=int(published[:4]) if published else None,
            barcodes=[isbn] if isbn else [],
            details={key: value for key, value in values.items() if value not in (None, "", [])},
            image=image_address(OPEN_LIBRARY, _cover(details.get("covers"))),
            picture=image_address(OPEN_LIBRARY, large and f"{large}?default=false"),
        )


class EditionCover:
    """The front of one edition, asked for by its Open Library id."""

    key = "openlibrary"
    batch = 1

    def pictures(self, access: Access, ref: str, also: Sequence[str]) -> Iterator[CoverPicture]:
        picture = OpenLibrary().fetch(access, ref, False).picture
        if picture is None:
            raise NotFound("Open Library has no cover of that edition")
        yield CoverPicture(access.web.get_image(OPEN_LIBRARY, picture))

    def forget(self, access: Access, ref: str) -> None:
        access.cache.remove(OPEN_LIBRARY, [f"edition:{ref}"])
