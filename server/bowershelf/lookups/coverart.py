"""Front covers from the Cover Art Archive, for a release known by its Discogs number.

MusicBrainz says which of its releases link to that Discogs release. When none of those
has a front, the album's cover is taken: that of their release group, or of the group
linked to the Discogs master. Nothing is matched by barcode or name, which could give
another album's sleeve.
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
from bowershelf.lookups.discogs import master
from bowershelf.lookups.http import Web

_MB_API = "https://musicbrainz.org/ws/2/url"
_MB_RELEASE = "https://musicbrainz.org/ws/2/release"
_ARCHIVE = "https://coverartarchive.org/release"
_ARCHIVE_GROUP = "https://coverartarchive.org/release-group"
_DISCOGS_PAGE = "https://www.discogs.com/release/"
_DISCOGS_MASTER = "https://www.discogs.com/master/"
_PROBE_RELEASE = "249504"
_PROBE_MBID = "76df3287-6cda-33eb-8e9a-044b5e15ffdd"
MOST_RELEASES = 3


def _about(web: Web, resource: str, inc: str) -> object:
    params = {"resource": resource, "inc": inc, "fmt": "json"}
    return web.get_json(MUSICBRAINZ, _MB_API, params)


def _linked(web: Web, number: str) -> object:
    return _about(web, f"{_DISCOGS_PAGE}{number}", "release-rels")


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
    release_group: _MbRelease | None = None  # MusicBrainz writes this one with "_"


class _Url(_Reply):
    relations: list[_Relation] = Field(default_factory=list)


class _MbReleaseReply(_Reply):
    release_group: _MbRelease | None = Field(None, alias="release-group")  # and this with "-"


def _parsed[Model: _Reply](model: type[Model], value: object) -> Model:
    try:
        return model.model_validate(value)
    except ValidationError:
        raise Failed("MusicBrainz sent a reply that cannot be read") from None


def _releases(access: Access, number: str) -> list[str]:
    key = f"release:{number}"
    stored: list[str] | None = access.cache.get(MUSICBRAINZ, key)
    if stored is not None:
        return stored
    try:
        reply = _parsed(_Url, _linked(access.web, number))
    except NotFound:  # MusicBrainz does not know the address
        reply = _Url()
    found = [str(item.release.id) for item in reply.relations if item.release is not None]
    found = list(dict.fromkeys(found))[:MOST_RELEASES]
    access.cache.put_many(MUSICBRAINZ, {key: found})
    return found


def _group_of(access: Access, release: str) -> str:
    """The release group of a release, or "" when it has none."""
    key = f"group-of:{release}"
    stored: str | None = access.cache.get(MUSICBRAINZ, key)
    if stored is not None:
        return stored
    params = {"inc": "release-groups", "fmt": "json"}
    try:
        value = access.web.get_json(MUSICBRAINZ, f"{_MB_RELEASE}/{release}", params)
        group = _parsed(_MbReleaseReply, value).release_group
    except NotFound:
        group = None
    found = "" if group is None else str(group.id)
    access.cache.put_many(MUSICBRAINZ, {key: found})
    return found


def _master_groups(access: Access, number: str) -> list[str]:
    """The release groups linked to the master of a Discogs release."""
    key = f"master-groups:{number}"
    stored: list[str] | None = access.cache.get(MUSICBRAINZ, key)
    if stored is not None:
        return stored
    page = master(access, int(number))
    if page is None:
        return []
    try:
        value = _about(access.web, f"{_DISCOGS_MASTER}{page}", "release-group-rels")
        reply = _parsed(_Url, value)
    except NotFound:
        reply = _Url()
    found = [str(r.release_group.id) for r in reply.relations if r.release_group is not None]
    found = list(dict.fromkeys(found))[:MOST_RELEASES]
    access.cache.put_many(MUSICBRAINZ, {key: found})
    return found


def _front(access: Access, address: str) -> bytes | None:
    try:
        return access.web.get_image(COVER_ART, address)
    except NotFound:
        return None


def _album_groups(access: Access, number: str, releases: list[str]) -> Iterator[str]:
    """Where the album's cover may be, best first. Each is asked for only when reached."""
    tried: set[str] = set()
    for release in releases:
        group = _group_of(access, release)
        if group and group not in tried:
            tried.add(group)
            yield group
    for group in _master_groups(access, number):
        if group not in tried:
            yield group


class ReleaseCover:
    """The front of a release, asked for by its Discogs number; failing that, the album's."""

    key = "coverartarchive"
    batch = 1

    def pictures(self, access: Access, ref: str, also: Sequence[str]) -> Iterator[CoverPicture]:
        if not (ref.isascii() and ref.isdecimal()):
            raise BadQuery("That is not a Discogs release")
        # Only "there is none" moves on. Trouble never settles for an album cover.
        releases = _releases(access, ref)
        for release in releases:
            data = _front(access, f"{_ARCHIVE}/{release}/front-500")
            if data is not None:
                yield CoverPicture(data)
                return
        for group in _album_groups(access, ref, releases):
            data = _front(access, f"{_ARCHIVE_GROUP}/{group}/front-500")
            if data is not None:
                yield CoverPicture(data, album=True)
                return
        raise NotFound("The Cover Art Archive has no front for that release")

    def forget(self, access: Access, ref: str) -> None:
        kept: list[str] = access.cache.get(MUSICBRAINZ, f"release:{ref}") or []
        keys = [f"release:{ref}", f"master-groups:{ref}"]
        access.cache.remove(MUSICBRAINZ, [*keys, *(f"group-of:{release}" for release in kept)])
