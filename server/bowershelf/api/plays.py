"""Plays: that a title was played or read through, on one day, by one or more people.

A play is a shared record: either person can correct or delete any of them.
"""

import re
from datetime import date, timedelta
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from pydantic import Field, StringConstraints

from bowershelf import store
from bowershelf.api.catalogue import Body, Save, deleted, live_title, submitted
from bowershelf.categories.contract import Category
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.config import zone
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.ids import canonical_id
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")

_DAY = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_EARLIEST = date(1900, 1, 1)
# The time zone that is furthest ahead. No phone's today is later than the day there.
_AHEAD = timedelta(hours=14)

Day = Annotated[str, StringConstraints(max_length=32)]
People = Annotated[list[UUID], Field(max_length=100)]


class NewPlay(Body):
    id: UUID | None = None
    title_id: UUID
    played_on: Day | None = None  # left out: today in the server's time zone
    user_ids: People | None = None  # left out: whoever is signed in


class PlayChanges(Body):
    played_on: Day = ""
    user_ids: People = Field(default_factory=list)


def _day(writer: Writer, text: str) -> str:
    try:
        day = date.fromisoformat(text) if _DAY.fullmatch(text) else None
    except ValueError:
        day = None
    if day is None or day < _EARLIEST:
        raise api_error(422, "bad_date", "A date is written year-month-day, from 1900 on")
    if day > (writer.now + _AHEAD).date():
        raise api_error(422, "future_date", "A play cannot be in the future")
    return text


def _people(writer: Writer, user_ids: list[UUID]) -> list[str]:
    people = sorted({str(user_id) for user_id in user_ids})
    if not people:
        raise api_error(422, "nobody", "Somebody has to have taken part")
    if not all(store.user_exists(writer.connection, person) for person in people):
        raise api_error(422, "unknown_person", "That is not one of the people here")
    return people


def create_play(
    writer: Writer, category: Category | None, body: NewPlay, queued: bool, time_zone: str
) -> Record:
    """A new play of a live title. One that waited on a phone did happen: a copy deleted
    since is then enough to have played.
    """
    if category is None or category.plays is None:
        raise api_error(422, "no_plays", "Plays are not recorded for this type")
    title_id = str(body.title_id)
    if not store.owned(writer.connection, title_id, ever=queued):
        raise api_error(409, "not_owned", "Only something that is owned can be played")
    played_on = body.played_on
    if played_on is None:
        played_on = writer.now.astimezone(zone(time_zone)).date().isoformat()
    play = {
        **writer.fresh(canonical_id(body.id)),
        "title_id": title_id,
        "played_on": _day(writer, played_on),
        "user_ids": _people(
            writer, [UUID(writer.user.id)] if body.user_ids is None else body.user_ids
        ),
        "app": writer.app,
    }
    writer.create("play", play)
    return play


@router.get("/plays")
def list_plays(
    user: CurrentUser,
    database: DatabaseDep,
    title_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=10**12)] = 0,
) -> dict[str, Any]:
    """The newest first, of one title or of all."""
    with database.read() as connection:
        wanted = None if title_id is None else live_title(connection, str(title_id))["id"]
        items, total = store.list_plays(connection, wanted, limit, offset)
    return {"items": items, "total": total}


@router.post("/plays", status_code=201)
def record_play(
    body: NewPlay,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    time_zone = request.app.state.settings.time_zone
    with database.write() as connection:
        title = live_title(connection, str(body.title_id))
        writer = Writer(connection, user, clock.now(), registry)
        return create_play(writer, registry.get(title["category"]), body, False, time_zone)


def change_play(writer: Writer, play_id: UUID, body: Save) -> Record:
    """Correct the day or the people of a play, at the version the caller saw."""
    changes = submitted(PlayChanges, body.changes)
    before = writer.current("play", play_id, body.version, body.changes)
    after = {**before}
    if "played_on" in changes:
        after["played_on"] = _day(writer, changes["played_on"])
    if "user_ids" in changes:
        after["user_ids"] = _people(writer, changes["user_ids"])
    return writer.save("play", before, after)


def bin_play(writer: Writer, play_id: UUID, version: int) -> Response:
    play = writer.current("play", play_id, version, {})
    deletion_id = uuid4().hex
    writer.remove("play", play, deletion_id)
    return deleted(deletion_id)


@router.patch("/plays/{play_id}")
def save_play(
    play_id: UUID,
    body: Save,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    with database.write() as connection:
        return change_play(Writer(connection, user, clock.now(), registry), play_id, body)


@router.delete("/plays/{play_id}", status_code=204)
def delete_play(
    play_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        return bin_play(Writer(connection, user, clock.now(), registry), play_id, version)
