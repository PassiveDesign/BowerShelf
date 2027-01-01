"""What a program with an app key can ask. Nothing else is open to it.

These routes are their own, so that no price, note, wish, mark or photo is ever read into
them and there is nothing to forget to leave out.
"""

import json
import logging
import sqlite3
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse
from pydantic import ConfigDict, Field, ValidationError

from bowershelf import store
from bowershelf.api.additions import MAX_ENTRIES, outcome, refusal
from bowershelf.api.catalogue import Body, Save, live_title
from bowershelf.api.covers import CoversDep
from bowershelf.api.plays import Day, NewPlay, People, bin_play, change_play, create_play
from bowershelf.api.sync import position
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.clock import Clock, ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.app_keys import AppKey, KeyDep
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1/app")
logger = logging.getLogger("bowershelf")

_DETAILS = ("bgg_id", "expansion_of", "min_players", "max_players", "play_time")

Limit = Annotated[int, Query(ge=1, le=500)]


def _board_games(registry: Registry) -> str:
    """The one type these routes know. Its own module says which, so that no core code does."""
    return next((category.key for category in registry if category.for_apps), "")


def _game(row: sqlite3.Row) -> dict[str, Any]:
    details = json.loads(row["details"])
    return {
        "id": row["title_id"],
        "name": row["name"],
        "year": row["year"],
        "version": row["version"],
        **{name: details.get(name) for name in _DETAILS},
        "owned": "now" if row["owned"] else "before",
        "cover": row["cover"],
    }


def _page(
    feed_id: str, after: int, rows: list[sqlite3.Row], limit: int
) -> tuple[list[sqlite3.Row], dict[str, Any]]:
    """The rows of one page, and where the next one starts. One row more was asked for."""
    page = rows[:limit]
    last = page[-1]["seq"] if page else after
    return page, {"next": f"{feed_id}:{last}", "has_more": len(rows) > limit}


@router.get("/games")
def games(
    key: KeyDep,
    database: DatabaseDep,
    registry: RegistryDep,
    since: str | None = None,
    limit: Limit = 200,
) -> dict[str, Any]:
    """Board games that are or were owned; with ``since``, only what changed."""
    with database.read() as connection:
        feed_id, after = position(connection, since)
        rows = store.changed_titles(connection, _board_games(registry), after, limit + 1)
    page, cursor = _page(feed_id, after, rows, limit)
    return {
        "items": [_game(row) for row in page if not row["gone"]],
        "deleted": [row["title_id"] for row in page if row["gone"]],
        **cursor,
    }


@router.get("/people")
def people(
    key: KeyDep, database: DatabaseDep, since: str | None = None, limit: Limit = 200
) -> dict[str, Any]:
    with database.read() as connection:
        feed_id, after = position(connection, since)
        rows = store.changed_people(connection, after, limit + 1)
    page, cursor = _page(feed_id, after, rows, limit)
    return {
        "items": [{"id": row["id"], "display_name": row["display_name"]} for row in page],
        "deleted": [],  # people cannot be removed
        **cursor,
    }


@router.get("/covers/{cover_id}")
def cover(
    cover_id: UUID,
    key: KeyDep,
    database: DatabaseDep,
    registry: RegistryDep,
    stored: CoversDep,
) -> FileResponse:
    """The small picture of a vendor's cover. Never anybody's photo."""
    missing = api_error(404, "not_found", "There is no such cover")
    with database.read() as connection:
        found = store.get(connection, "cover", str(cover_id))
        if found is None or found["deleted_at"] is not None:
            raise missing
        title = store.get(connection, "title", found["title_id"])
        if (
            title is None
            or title["deleted_at"] is not None
            or title["category"] != _board_games(registry)
            or not store.owned(connection, title["id"], ever=True)
        ):
            raise missing
    path = stored.files.path(found["id"], "small")
    if not path.is_file():
        raise missing
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


# Plays


class AppPlay(Body):
    id: UUID  # the program's own: how a resend is known
    title_id: UUID
    played_on: Day | None = None  # left out: today in the server's time zone
    user_ids: People  # never guessed


class AppEntry(Body):
    """One of a batch. The rest is checked by itself, so that one bad entry stops no other."""

    model_config = ConfigDict(extra="allow")
    id: UUID


class AppBatch(Body):
    plays: list[AppEntry] = Field(min_length=1, max_length=MAX_ENTRIES)


def _writer(
    connection: sqlite3.Connection, key: AppKey, clock: Clock, registry: Registry
) -> Writer:
    return Writer(connection, key.maker, clock.now(), registry, app=key.name)


def _add(writer: Writer, registry: Registry, key: AppKey, body: AppPlay, time_zone: str) -> str:
    """Record a play once, however often it is sent, by the rules of a queued addition."""
    connection = writer.connection
    if store.seen_before(connection, "play", str(body.id)):
        return "already"
    title = live_title(connection, str(body.title_id))
    category = _board_games(registry)
    if title["category"] != category:
        raise api_error(422, "not_a_board_game", "An app key records board games only")
    new = NewPlay(
        id=body.id, title_id=body.title_id, played_on=body.played_on, user_ids=body.user_ids
    )
    create_play(writer, registry.get(category), new, True, time_zone)
    store.set_app_key(connection, str(body.id), key.id)
    return "added"


def _of_board_game(connection: sqlite3.Connection, registry: Registry, play: Record) -> bool:
    title = store.get(connection, "title", play["title_id"])
    return title is not None and title["category"] == _board_games(registry)


def _shown(connection: sqlite3.Connection, key: AppKey, plays: list[Record]) -> list[Record]:
    made_by = store.app_keys_of(connection, [play["id"] for play in plays])
    fields = ("id", "title_id", "played_on", "user_ids", "version", "app")
    return [
        {**{name: play[name] for name in fields}, "mine": made_by[play["id"]] == key.id}
        for play in plays
    ]


@router.get("/plays")
def plays(
    key: KeyDep,
    database: DatabaseDep,
    registry: RegistryDep,
    title_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=10**12)] = 0,
) -> dict[str, Any]:
    """Everybody's plays of board games, the newest first."""
    category = _board_games(registry)
    with database.read() as connection:
        wanted = None
        if title_id is not None:
            title = live_title(connection, str(title_id))
            if title["category"] != category:
                raise api_error(404, "not_found", "There is no such record")
            wanted = title["id"]
        items, total = store.list_plays(connection, wanted, limit, offset, category=category)
        return {"items": _shown(connection, key, items), "total": total}


@router.post("/plays", status_code=201)
def record_play(
    body: AppPlay,
    request: Request,
    response: Response,
    key: KeyDep,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> dict[str, Any]:
    time_zone = request.app.state.settings.time_zone
    with database.write() as connection:
        status = _add(_writer(connection, key, clock, registry), registry, key, body, time_zone)
        play = store.get(connection, "play", str(body.id))
        if play is not None and (
            play["deleted_at"] is not None or not _of_board_game(connection, registry, play)
        ):
            play = None
        shown = None if play is None else _shown(connection, key, [play])[0]
    if status == "already":
        response.status_code = 200
    return {"status": status, "play": shown}


@router.post("/plays/batch")
def record_plays(
    body: AppBatch,
    request: Request,
    key: KeyDep,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> dict[str, list[dict[str, Any]]]:
    """Each is answered on its own, as queued additions are, and safe to send again."""
    time_zone = request.app.state.settings.time_zone
    results = []
    for entry in body.plays:
        record_id = str(entry.id)
        try:
            play = AppPlay.model_validate(entry.model_dump())
            with database.write() as connection:
                writer = _writer(connection, key, clock, registry)
                result = outcome(record_id, _add(writer, registry, key, play, time_zone))
        except (HTTPException, ValidationError) as error:
            result = refusal(record_id, error)
        except Exception:
            logger.exception("A play from an app could not be saved")
            result = outcome(
                record_id, "failed", code="failed", message="It could not be saved. Try again"
            )
        results.append(result)
    return {"results": results}


def _own_play(
    connection: sqlite3.Connection, registry: Registry, key: AppKey, play_id: UUID
) -> None:
    """Asked before the version is, so that a stale one does not show another's record."""
    play = store.get(connection, "play", str(play_id))
    if play is None or not _of_board_game(connection, registry, play):
        raise api_error(404, "not_found", "There is no such record")
    if store.app_keys_of(connection, [play["id"]])[play["id"]] != key.id:
        raise api_error(403, "not_your_play", "Only the app that recorded this play can change it")


@router.patch("/plays/{play_id}")
def save_play(
    play_id: UUID,
    body: Save,
    key: KeyDep,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    with database.write() as connection:
        _own_play(connection, registry, key, play_id)
        saved = change_play(_writer(connection, key, clock, registry), play_id, body)
        return _shown(connection, key, [saved])[0]


@router.delete("/plays/{play_id}", status_code=204)
def delete_play(
    play_id: UUID,
    version: int,
    key: KeyDep,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        _own_play(connection, registry, key, play_id)
        return bin_play(_writer(connection, key, clock, registry), play_id, version)
