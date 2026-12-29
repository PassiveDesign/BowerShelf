"""Discogs: releases by barcode, words or a pasted release address.

Only neutral facts are read from a reply. There is no field for a price, a sale or what
people think of a release, so none of those can be cached or shown.
"""

import re
import unicodedata
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from bowershelf.barcodes import BarcodeError, normalise
from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Candidate,
    Code,
    Comparison,
    Failed,
    Found,
    NotConfigured,
    NotFound,
    Results,
    Vendor,
)
from bowershelf.lookups.http import Web, image_address

KEY_NAME = "BOWERSHELF_DISCOGS_TOKEN"
API = "https://api.discogs.com"
PAGE = "https://www.discogs.com/release/"
PER_PAGE = 50
NOTICE = (
    "This application uses Discogs\u2019 API but is not affiliated with, sponsored or endorsed"
    " by Discogs. \u2018Discogs\u2019 is a trademark of Zink Media, LLC."
)
_PROBE_BARCODE = "5012394144777"
_MASTER = "That is a master page. Open one release and copy its address"
_NOT_AN_ADDRESS = "Paste the address of a Discogs release"
_SITE = re.compile(r"(?:https://)?(?:(?:www|m)\.)?discogs\.com(/\S*)", re.IGNORECASE)
_IN_PATH = re.compile(r"/release/([0-9]{1,10})(?=$|[-/])")
_SHORT = re.compile(r"\[r([0-9]{1,10})\]|r?([0-9]{1,10})")
_NO_YEAR = "Year not given"
_SIDE_CODES = frozenset({"mastering sid code", "mould sid code"})
_CODE = 500
_WHERE = 200
_CODES = 200
_ROLE = re.compile(r"\b(pressed|(re)?mastered|lacquer|cut|glass master\w*)\b", re.IGNORECASE)
_COMPANIES = 30
_NAME = 500
_NOTES = 10_000
_URL_TAG = re.compile(r"\[url(?:=[^\]]*)?\](.*?)\[/url\]", re.IGNORECASE | re.DOTALL)
_NAMED_TAG = re.compile(r"\[[almr]=([^\]]*)\]", re.IGNORECASE)
_DROPPED_TAG = re.compile(r"\[(?:[almr][0-9]+|/?[biu]|/?url(?:=[^\]]*)?)\]", re.IGNORECASE)


def release_id(text: str) -> int:
    """The number of the release a person pasted. The address itself is never requested."""
    text = text.strip()
    found: str | None = None
    if short := _SHORT.fullmatch(text):
        found = short[1] or short[2]
    elif site := _SITE.fullmatch(text):
        path = re.split(r"[?#]", site[1])[0]
        if inside := _IN_PATH.search(path):
            found = inside[1]
        elif "/master/" in path:
            raise BadQuery(_MASTER)
    if found is None or int(found) == 0:
        raise BadQuery(_NOT_AN_ADDRESS)
    return int(found)


# What a reply may look like. Unknown fields are dropped here, so they go no further.


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _Artist(_Reply):
    name: str | None = None
    anv: str | None = None


class _Label(_Reply):
    name: str | None = None
    catno: str | None = None


class _Format(_Reply):
    name: str | None = None
    qty: str | None = None
    text: str | None = None
    descriptions: list[str] | None = None


class _Track(_Reply):
    position: str | None = None
    title: str | None = None
    duration: str | None = None
    type_: str | None = None


class _Identifier(_Reply):
    type: str | None = None
    value: str | None = None
    description: str | None = None


class _Company(_Reply):
    name: str | None = None
    catno: str | None = None
    entity_type_name: str | None = None


class _Credit(_Reply):
    name: str | None = None
    anv: str | None = None
    role: str | None = None


class _Image(_Reply):
    type: str | None = None
    uri: str | None = None


class _Release(_Reply):
    id: int
    title: str | None = None
    year: str | int | None = None
    country: str | None = None
    released: str | None = None
    thumb: str | None = None
    artists: list[_Artist] | None = None
    labels: list[_Label] | None = None
    formats: list[_Format] | None = None
    genres: list[str] | None = None
    styles: list[str] | None = None
    tracklist: list[_Track] | None = None
    identifiers: list[_Identifier] | None = None
    images: list[_Image] | None = None
    companies: list[_Company] | None = None
    extraartists: list[_Credit] | None = None
    notes: str | None = None
    master_id: Any = None


class _Result(_Reply):
    id: int
    title: str | None = None
    year: str | int | None = None
    country: str | None = None
    format: list[str] | None = None
    label: list[str] | None = None
    catno: str | None = None
    thumb: str | None = None


class _Pagination(_Reply):
    pages: int = 1


class _Search(_Reply):
    results: list[_Result] = Field(default_factory=list)
    pagination: _Pagination = Field(default_factory=_Pagination)


# What is kept: the same facts under plain names.


@dataclass(frozen=True)
class Format:
    name: str
    quantity: int
    descriptions: list[str]
    text: str


@dataclass(frozen=True)
class Track:
    position: str
    title: str
    duration: str
    kind: str


@dataclass(frozen=True)
class Release:
    id: int
    title: str
    year: int | None
    country: str
    released: str
    artists: list[str]  # as credited on this release
    labels: list[tuple[str, str]]  # name, catalogue number
    formats: list[Format]
    genres: list[str]
    styles: list[str]
    tracks: list[Track]
    barcodes: list[str]  # as printed, not yet checked
    image: str | None
    codes: list[Code]  # etched or stamped on the record itself
    companies: list[tuple[str, str]]  # role, name: who pressed, mastered or cut it
    notes: str
    master: int | None = None  # the number of the master page, if it has one


def _quantity(text: str | None) -> int:
    return int(text) if text and re.fullmatch(r"[0-9]{1,4}", text) else 1


def _year(value: str | int | None) -> int | None:
    """A missing year arrives as nothing, ``0`` or an empty text."""
    text = str(value or "").strip()
    return int(text) if re.fullmatch(r"[0-9]{1,4}", text) and int(text) else None


def release_date(released: str) -> str | None:
    """``1987-00-00`` is a year, ``1987-05-00`` a month. Anything odd is left out."""
    text = re.sub(r"(-00){1,2}$", "", released.strip())
    if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", text):
        return None
    try:
        date.fromisoformat((text + "-01-01")[:10])
    except ValueError:
        return None
    return text


def runouts(identifiers: list[_Identifier]) -> list[Code]:
    """The codes that tell pressings apart, in the order sent.

    A value typed as a barcode that is not a usable barcode is a code somebody filed there.
    """
    codes: list[Code] = []
    for item in identifiers:
        kind, value = (item.type or "").strip(), (item.value or "").strip()
        if not value or value.lower() == "none":
            continue
        if kind == "Barcode":
            try:
                normalise(value)
                continue
            except BarcodeError:
                pass
        elif not (kind.lower().startswith("matrix") or kind.lower() in _SIDE_CODES):
            continue
        where = (item.description or "").strip()
        codes.append(Code(value[:_CODE], where[:_WHERE], kind[:_WHERE]))
    return codes[:_CODES]


def _companies(reply: _Release) -> list[tuple[str, str]]:
    rows = [(item.entity_type_name, item.name) for item in reply.companies or []]
    rows += [(item.role, item.anv or item.name) for item in reply.extraartists or []]
    found: dict[tuple[str, str], None] = {}
    for role, name in rows:
        role, name = (role or "").strip()[:_WHERE], (name or "").strip()[:_NAME]
        if name and _ROLE.search(role):
            found[(role, name)] = None
    return list(found)[:_COMPANIES]


def clean_notes(text: str) -> str:
    """Notes as plain text: no control characters, and no markup codes of the vendor's."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = "".join(c for c in text if c == "\n" or unicodedata.category(c) != "Cc")
    text = _URL_TAG.sub(r"\1", text)
    text = _NAMED_TAG.sub(r"\1", text)
    return _DROPPED_TAG.sub("", text).strip()[:_NOTES]


def _release(reply: _Release) -> Release:
    images = reply.images or []
    primary = [image for image in images if image.type == "primary"] + images
    return Release(
        id=reply.id,
        title=(reply.title or "").strip(),
        year=_year(reply.year),
        country=reply.country or "",
        released=reply.released or "",
        artists=[a.anv or a.name or "" for a in reply.artists or []],
        labels=[(item.name or "", item.catno or "") for item in reply.labels or []],
        formats=[
            Format(f.name or "", _quantity(f.qty), f.descriptions or [], f.text or "")
            for f in reply.formats or []
        ],
        genres=reply.genres or [],
        styles=reply.styles or [],
        tracks=[
            Track(t.position or "", t.title or "", t.duration or "", t.type_ or "")
            for t in reply.tracklist or []
        ],
        barcodes=[i.value or "" for i in reply.identifiers or [] if i.type == "Barcode"],
        image=next((image.uri for image in primary if image.uri), reply.thumb),
        codes=runouts(reply.identifiers or []),
        companies=_companies(reply),
        notes=clean_notes(reply.notes or ""),
        master=reply.master_id if type(reply.master_id) is int and reply.master_id > 0 else None,
    )


def _stored_release(value: dict[str, Any]) -> Release:
    return Release(
        **{
            **value,
            "labels": [tuple(pair) for pair in value["labels"]],
            "formats": [Format(**item) for item in value["formats"]],
            "tracks": [Track(**item) for item in value["tracks"]],
            "codes": [Code(**item) for item in value["codes"]],
            "companies": [tuple(pair) for pair in value["companies"]],
        }
    )


def format_text(formats: list[Format]) -> str:
    """The quantity, the name and the descriptions, such as ``2 \u00d7 Cassette, Album``."""
    parts = []
    for item in formats:
        words = ", ".join(word for word in [item.name, *item.descriptions] if word)
        parts.append(f"{item.quantity} \u00d7 {words}" if item.quantity > 1 else words)
    return " + ".join(part for part in parts if part)


def _line(*parts: object) -> str:
    return " \u00b7 ".join(str(part) for part in parts if part)


def _headers(web: Web) -> dict[str, str]:
    return {
        "Authorization": f"Discogs token={web.key(KEY_NAME)}",
        "Accept": "application/vnd.discogs.v2.plaintext+json",
    }


def _get(web: Web, path: str, params: dict[str, str | int] | None = None) -> object:
    return web.get_json(DISCOGS, f"{API}{path}", params, _headers(web))


def _probe(web: Web) -> None:
    _get(web, "/database/search", {"barcode": _PROBE_BARCODE, "per_page": 1})


DISCOGS = Vendor(
    key="discogs",
    label="Discogs",
    hosts={"api.discogs.com": 1.0},
    probe=_probe,
    needs=(KEY_NAME,),
    image_hosts=("i.discogs.com",),
    cache_seconds=5 * 60 * 60,  # the terms allow six hours
    notice=NOTICE,
    page="https://www.discogs.com/",
)


def _parsed[Model: _Reply](model: type[Model], value: object) -> Model:
    try:
        return model.model_validate(value)
    except ValidationError:
        raise Failed("Discogs sent a reply that cannot be read") from None


def _candidate(value: dict[str, Any]) -> Candidate:
    return Candidate(**value)


def _from_result(result: _Result) -> Candidate:
    return Candidate(
        ref=str(result.id),
        name=result.title or f"Release {result.id}",
        detail=_line(
            _year(result.year) or _NO_YEAR,
            result.country,
            ", ".join(result.format or []),
            next(iter(result.label or []), ""),
            result.catno,
        ),
        link=f"{PAGE}{result.id}",
        image=image_address(DISCOGS, result.thumb),
        formats=result.format or [],
    )


def load(access: Access, number: int, fresh: bool) -> Release:
    key = f"release:{number}"
    stored = None if fresh else access.cache.get(DISCOGS, key)
    if stored is not None:
        return _stored_release(stored)
    release = _release(_parsed(_Release, _get(access.web, f"/releases/{number}")))
    access.cache.put_many(DISCOGS, {key: asdict(release)})
    return release


def master(access: Access, number: int) -> int | None:
    """The number of a release's master page, if it has one and there is a key to ask with."""
    try:
        access.web.key(KEY_NAME)
        return load(access, number, fresh=False).master
    except (NotConfigured, NotFound):
        return None


class Discogs:
    """The provider for any category whose things are Discogs releases."""

    vendor = DISCOGS

    def __init__(self, search_format: str, to_details: Callable[[Release], dict[str, Any]]) -> None:
        self._format = search_format
        self._to_details = to_details

    def search(self, access: Access, by: str, text: str) -> Results:
        access.web.key(KEY_NAME)  # without a key, not even the cache answers
        if by == "release_url":
            return self._one(access, release_id(text))
        if by in ("barcode", "scan"):
            try:
                code = normalise(text)
            except BarcodeError as error:
                raise BadQuery(str(error)) from None
            # A code with a leading zero is printed, and often entered, with 12 digits.
            if len(code) == 13 and code.startswith("0"):
                if by == "scan":  # one scan, one call
                    return self._search(access, {"barcode": code[1:]})
                first = self._search(access, {"barcode": code[1:]})
                if first.candidates:
                    return first
            return self._search(access, {"barcode": code})
        if by == "text":
            return self._search(access, {"q": text, "format": self._format})
        raise BadQuery("Discogs cannot be searched that way")

    def _search(self, access: Access, asked: dict[str, str]) -> Results:
        params: dict[str, str | int] = {**asked, "type": "release", "per_page": PER_PAGE}
        key = "search:" + "&".join(f"{name}={value}" for name, value in sorted(asked.items()))
        stored = access.cache.get(DISCOGS, key)
        if stored is None:
            reply = _parsed(_Search, _get(access.web, "/database/search", params))
            results = Results(
                [_from_result(item) for item in reply.results], reply.pagination.pages > 1
            )
            access.cache.put_many(DISCOGS, {key: asdict(results)})
            return results
        return Results([_candidate(item) for item in stored["candidates"]], stored["more"])

    def _one(self, access: Access, number: int) -> Results:
        release = load(access, number, fresh=False)
        artists = ", ".join(artist for artist in release.artists if artist)
        label, catalogue_number = next(iter(release.labels), ("", ""))
        return Results(
            [
                Candidate(
                    ref=str(number),
                    name=" - ".join(part for part in (artists, release.title) if part),
                    detail=_line(
                        release.year or _NO_YEAR,
                        release.country,
                        format_text(release.formats),
                        label,
                        catalogue_number,
                    ),
                    link=f"{PAGE}{number}",
                    image=image_address(DISCOGS, release.image),
                    formats=[item.name for item in release.formats if item.name],
                )
            ]
        )

    def compare(self, access: Access, ref: str) -> Comparison:
        """Read through the cache, so that choosing the release afterwards costs no call."""
        access.web.key(KEY_NAME)
        release = load(access, release_id(ref), fresh=False)
        return Comparison(
            ref=str(release.id),
            year=release.year,
            date=release_date(release.released) or "",
            country=release.country[:_NAME],
            format=format_text(release.formats)[:_NAME],
            companies=release.companies,
            codes=release.codes,
            notes=release.notes,
        )

    def fetch(self, access: Access, ref: str, fresh: bool) -> Found:
        access.web.key(KEY_NAME)
        release = load(access, release_id(ref), fresh)
        if not release.title:
            raise Failed("Discogs sent a release without a title")
        barcodes: list[str] = []
        for printed in release.barcodes:
            try:
                code = normalise(printed)
            except BarcodeError:
                continue
            if code not in barcodes:
                barcodes.append(code)
        return Found(
            ref=str(release.id),
            link=f"{PAGE}{release.id}",
            name=release.title[:500],
            year=release.year,
            barcodes=barcodes[:100],
            details=self._to_details(release),
            image=image_address(DISCOGS, release.image),
        )
