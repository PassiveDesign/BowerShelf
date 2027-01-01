"""The sync feed: one item per committed write, in commit order.

A client stores ``next`` and passes it back as ``since``. Items are read by sequence
number, never by offset, so writes made between pages cannot shift them.
"""

import json
import re
import sqlite3
from typing import Annotated, Any

from fastapi import APIRouter, Query

from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")

_CURSOR = re.compile(r"([0-9a-f]{32}):([0-9]{1,18})")


def position(connection: sqlite3.Connection, since: str | None) -> tuple[str, int]:
    """The feed's id and the number a cursor stands at; 0 for the beginning."""
    feed_id = connection.execute("SELECT value FROM meta WHERE key = 'feed_id'").fetchone()[0]
    if since is None or since == "0":
        return feed_id, 0
    match = _CURSOR.fullmatch(since)
    if not match:
        raise api_error(422, "bad_cursor", "That is not a sync cursor")
    after = int(match[2])
    highest = connection.execute("SELECT COALESCE(MAX(seq), 0) FROM changes").fetchone()[0]
    if match[1] != feed_id or after > highest:
        raise api_error(410, "resync_required", "Start the sync again from the beginning")
    return feed_id, after


@router.get("/sync")
def sync(
    user: CurrentUser,
    database: DatabaseDep,
    since: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> dict[str, Any]:
    with database.read() as connection:
        feed_id, after = position(connection, since)
        rows = connection.execute(
            "SELECT seq, entity_type, entity_id, op, version, data FROM changes"
            " WHERE seq > ? ORDER BY seq LIMIT ?",
            (after, limit + 1),
        ).fetchall()
        page = rows[:limit]
        last = page[-1]["seq"] if page else after
        remaining = connection.execute(
            "SELECT COUNT(*) FROM changes WHERE seq > ?", (last,)
        ).fetchone()[0]
    return {
        "changes": [
            {
                "seq": row["seq"],
                "type": row["entity_type"],
                "id": row["entity_id"],
                "op": row["op"],
                "version": row["version"],
                "data": None if row["data"] is None else json.loads(row["data"]),
            }
            for row in page
        ],
        "next": f"{feed_id}:{last}",
        "has_more": len(rows) > limit,
        "remaining": remaining,  # items after this page, for showing progress
    }
