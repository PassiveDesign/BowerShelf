"""What a Discogs release says about a record. Nothing is guessed."""

import re
from datetime import date
from typing import Any

from bowershelf.lookups.discogs import Release, format_text

FORMAT = "Vinyl"
_TEXT = 500
_LIST = 100
_TRACKS = 500
# Discogs marks namesakes "(2)" and name variations "*".
_SUFFIX = re.compile(r"(\s*\([0-9]+\)|\*)+$")
_SIZE = re.compile(r'[0-9]+"')


def _cut(text: str) -> str:
    return text.strip()[:_TEXT]


def _texts(items: list[str]) -> list[str]:
    return [cut for item in items if (cut := _cut(item))][:_LIST]


def _release_date(released: str) -> str | None:
    """``1987-00-00`` is a year, ``1987-05-00`` a month. Anything odd is left out."""
    text = re.sub(r"(-00){1,2}$", "", released.strip())
    if not re.fullmatch(r"[0-9]{4}(-[0-9]{2}(-[0-9]{2})?)?", text):
        return None
    try:
        date.fromisoformat((text + "-01-01")[:10])
    except ValueError:
        return None
    return text


def details(release: Release) -> dict[str, Any]:
    records = [item for item in release.formats if item.name == FORMAT]
    words = [word.strip() for item in records for word in item.descriptions]
    label, number = next(iter(release.labels), ("", ""))
    tracks = [
        {
            name: _cut(value)
            for name, value in (
                ("position", track.position),
                ("title", track.title),
                ("duration", track.duration),
            )
            if _cut(value)
        }
        for track in release.tracks
        if track.kind in ("", "track")
    ]
    found: dict[str, Any] = {
        "artists": _texts([_SUFFIX.sub("", name.strip()) for name in release.artists]),
        "label": _cut(label),
        "catalogue_number": "" if number.strip().lower() == "none" else _cut(number),
        "country": _cut(release.country),
        "release_date": _release_date(release.released),
        "format_text": _cut(format_text(release.formats)),
        "discs": sum(item.quantity for item in records) or None,
        "size": next((_cut(word) for word in words if _SIZE.fullmatch(word)), None),
        "speed": next((_cut(word) for word in words if word.endswith("RPM")), None),
        "colour": next((_cut(item.text) for item in records if _cut(item.text)), None),
        "genres": _texts(release.genres),
        "styles": _texts(release.styles),
        "track_list": [track for track in tracks if track][:_TRACKS],
        "discogs_id": release.id,
    }
    return {name: value for name, value in found.items() if value not in (None, "", [])}
