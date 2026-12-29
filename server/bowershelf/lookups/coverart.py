"""Front covers from the Cover Art Archive, for a release known by its Discogs number.

MusicBrainz says which of its releases link to that Discogs release. Nothing is matched
by barcode or name, which could give another pressing's sleeve.
"""

from collections.abc import Iterator, Sequence
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    CoverPicture,
    Failed,
    NotFound,
    Vendor,
)
from bowershelf.lookups.http import Web

_MB_API = "https://musicbrainz.org/ws/2/url"
_ARCHIVE = "https://coverartarchive.org/release"
_DISCOGS_PAGE = "https://www.discogs.com/release/"
_PROBE_RELEASE = "249504"
_PROBE_MBID = "76df3287-6cda-33eb-8e9a-044b5e15ffdd"
MOST_RELEASES = 3


def _linked(web: Web, number: str) -> object:
    params = {"resource": f"{_DISCOGS_PAGE}{number}", "inc": "release-rels", "fmt": "json"}
    return web.get_json(MUSICBRAINZ, _MB_API, params)


def _probe_musicbrainz(web: Web) -> None:
    _linked(web, _PROBE_RELEASE)


def _probe_archive(web: Web) -> None:
    web.get_image(COVER_ART, f"{_ARCHIVE}/{_PROBE_MBID}/front-250")


MUSICBRAINZ = Vendor(
    key="musicbrainz",
    label="MusicBrainz",
    hosts={"musicbrainz.org": 1.1},
    probe=_probe_musicbrainz,
    contact_in_agent=True,
    notice="Release matches from MusicBrainz.",
    page="https://musicbrainz.org/",
)
COVER_ART = Vendor(
    key="coverartarchive",
    label="Cover Art Archive",
    # The archive answers with a redirect to one of its own storage hosts.
    hosts={"coverartarchive.org": 1.0, "archive.org": 1.0, ".archive.org": 1.0},
    probe=_probe_archive,
    contact_in_agent=True,
    notice="Covers from the Cover Art Archive.",
    page="https://coverartarchive.org/",
)


class _Reply(BaseModel):
    model_config = ConfigDict(extra="ignore")


class _MbRelease(_Reply):
    id: UUID


class _Relation(_Reply):
    release: _MbRelease | None = None


class _Url(_Reply):
    relations: list[_Relation] = Field(default_factory=list)


def _releases(access: Access, number: str) -> list[str]:
    key = f"release:{number}"
    stored: list[str] | None = access.cache.get(MUSICBRAINZ, key)
    if stored is not None:
        return stored
    try:
        reply = _Url.model_validate(_linked(access.web, number))
    except NotFound:  # MusicBrainz does not know the address
        reply = _Url()
    except ValidationError:
        raise Failed("MusicBrainz sent a reply that cannot be read") from None
    found = [str(item.release.id) for item in reply.relations if item.release is not None]
    found = list(dict.fromkeys(found))[:MOST_RELEASES]
    access.cache.put_many(MUSICBRAINZ, {key: found})
    return found


class ReleaseCover:
    """The front of a release, asked for by its Discogs number."""

    key = "coverartarchive"
    batch = 1

    def pictures(self, access: Access, ref: str, also: Sequence[str]) -> Iterator[CoverPicture]:
        if not (ref.isascii() and ref.isdecimal()):
            raise BadQuery("That is not a Discogs release")
        for release in _releases(access, ref):
            try:
                data = access.web.get_image(COVER_ART, f"{_ARCHIVE}/{release}/front-500")
            except NotFound:
                continue
            yield CoverPicture(data)
            return
        raise NotFound("The Cover Art Archive has no front for that release")

    def forget(self, access: Access, ref: str) -> None:
        pass
