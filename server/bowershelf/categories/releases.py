"""What the categories whose things are Discogs releases share. Nothing is guessed."""

import re
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import Field

from bowershelf.categories.contract import Details, LookupSpec, Text
from bowershelf.categories.dates import PartialDate
from bowershelf.lookups.contract import CoverRef
from bowershelf.lookups.coverart import COVER_ART, MUSICBRAINZ, ReleaseCover
from bowershelf.lookups.discogs import DISCOGS, Discogs, Release, format_text, release_date

VENDORS = (DISCOGS, MUSICBRAINZ, COVER_ART)

# Goldmine grades.
Grade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P"]
SleeveGrade = Literal["M", "NM", "VG+", "VG", "G+", "G", "F", "P", "generic"]

Texts = Annotated[list[Text], Field(max_length=100)]

_TEXT = 500
_LIST = 100
_TRACKS = 500
# Discogs marks namesakes "(2)" and name variations "*".
_SUFFIX = re.compile(r"(\s*\([0-9]+\)|\*)+$")


class Track(Details):
    position: Text | None = None
    title: Text | None = None
    duration: Text | None = None


class ReleaseDetails(Details):
    artists: Texts | None = None
    label: Text | None = None
    catalogue_number: Text | None = None
    country: Text | None = None
    release_date: PartialDate | None = None
    format_text: Text | None = None
    discs: int | None = Field(None, ge=1)
    genres: Texts | None = None
    styles: Texts | None = None
    track_list: Annotated[list[Track], Field(max_length=500)] | None = None
    discogs_id: int | None = Field(None, gt=0)


def discogs_ref(details: dict[str, Any]) -> str | None:
    number = details.get("discogs_id")
    return str(number) if isinstance(number, int) else None


def identities(details: dict[str, Any]) -> tuple[str, ...]:
    number = discogs_ref(details)
    return () if number is None else (f"discogs:{number}",)


def cover(details: dict[str, Any]) -> CoverRef | None:
    # Never the Discogs picture: its terms do not allow keeping it.
    number = discogs_ref(details)
    return None if number is None else CoverRef(ReleaseCover(), number)


def cut(text: str) -> str:
    return text.strip()[:_TEXT]


def _texts(items: list[str]) -> list[str]:
    return [kept for item in items if (kept := cut(item))][:_LIST]


def filled(found: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in found.items() if value not in (None, "", [])}


def release_details(release: Release, format_names: tuple[str, ...]) -> dict[str, Any]:
    """The details of a release, counting the discs of the named formats."""
    wanted = [item for item in release.formats if item.name in format_names]
    label, number = next(iter(release.labels), ("", ""))
    tracks = [
        {
            name: cut(value)
            for name, value in (
                ("position", track.position),
                ("title", track.title),
                ("duration", track.duration),
            )
            if cut(value)
        }
        for track in release.tracks
        if track.kind in ("", "track")
    ]
    found: dict[str, Any] = {
        "artists": _texts([_SUFFIX.sub("", name.strip()) for name in release.artists]),
        "label": cut(label),
        "catalogue_number": "" if number.strip().lower() == "none" else cut(number),
        "country": cut(release.country),
        "release_date": release_date(release.released),
        "format_text": cut(format_text(release.formats)),
        "discs": sum(item.quantity for item in wanted) or None,
        "genres": _texts(release.genres),
        "styles": _texts(release.styles),
        "track_list": [track for track in tracks if track][:_TRACKS],
        "discogs_id": release.id,
    }
    return filled(found)


def discogs_lookup(
    search_format: str,
    format_names: tuple[str, ...],
    to_details: Callable[[Release], dict[str, Any]],
) -> LookupSpec:
    """The Discogs lookup of a category whose releases have one of these formats."""
    provider = Discogs(search_format, to_details)
    return LookupSpec(
        "discogs",
        "Discogs",
        ("barcode", "text", "release_url"),
        provider=provider,
        ref=discogs_ref,
        compare=provider.compare,
        scans=(),
        claims=lambda candidate: any(name in format_names for name in candidate.formats),
    )
