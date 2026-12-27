"""What a Discogs release says about a record. Nothing is guessed."""

import re
from typing import Any

from bowershelf.categories import releases
from bowershelf.lookups.discogs import Release

FORMAT = "Vinyl"
_SIZE = re.compile(r'[0-9]+"')


def details(release: Release) -> dict[str, Any]:
    records = [item for item in release.formats if item.name == FORMAT]
    words = [word.strip() for item in records for word in item.descriptions]
    found: dict[str, Any] = {
        "size": next((releases.cut(word) for word in words if _SIZE.fullmatch(word)), None),
        "speed": next((releases.cut(word) for word in words if word.endswith("RPM")), None),
        "colour": next(
            (releases.cut(item.text) for item in records if releases.cut(item.text)), None
        ),
    }
    return {**releases.release_details(release, (FORMAT,)), **releases.filled(found)}
