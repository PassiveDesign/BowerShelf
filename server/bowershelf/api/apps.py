"""What a program with an app key can ask. Nothing else is open to it.

These routes are their own, so that no price, note, wish, mark or photo is ever read into
them and there is nothing to forget to leave out.
"""

import json
import sqlite3
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from fastapi.responses import FileResponse

from bowershelf import store
from bowershelf.api.covers import CoversDep
from bowershelf.api.sync import position
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.app_keys import KeyDep

router = APIRouter(prefix="/api/v1/app")

BOARD_GAME = "board_game"  # the one type these routes know
_DETAILS = ("bgg_id", "expansion_of", "min_players", "max_players", "play_time")

Limit = Annotated[int, Query(ge=1, le=500)]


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
    key: KeyDep, database: DatabaseDep, since: str | None = None, limit: Limit = 200
) -> dict[str, Any]:
    """Board games that are or were owned; with ``since``, only what changed."""
    with database.read() as connection:
        feed_id, after = position(connection, since)
        rows = store.changed_titles(connection, BOARD_GAME, after, limit + 1)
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
def cover(cover_id: UUID, key: KeyDep, database: DatabaseDep, stored: CoversDep) -> FileResponse:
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
            or title["category"] != BOARD_GAME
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
