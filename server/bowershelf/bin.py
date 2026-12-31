"""Deleted things: what is in the bin, bringing them back, and the purge after 30 days.

Everything one delete removed shares a ``deletion_id``, so an undo restores exactly that.
"""

import logging
import sqlite3
from datetime import datetime, timedelta

from bowershelf import covers, store
from bowershelf.clock import format_time
from bowershelf.db import Database
from bowershelf.errors import api_error
from bowershelf.photos import FILES_LOCK, PhotoStore
from bowershelf.store import SHARED, Kind, Record
from bowershelf.writer import Writer

logger = logging.getLogger("bowershelf")

KEPT = timedelta(days=30)
# Parents before children: the order of restoring, and of naming a group.
_ORDER: tuple[tuple[Kind, str], ...] = (
    ("title", "titles"),
    ("copy", "copies"),
    ("wishlist", "wishlist_entries"),
    ("play", "plays"),
    ("rating", "ratings"),
    ("status", "statuses"),
    ("playtime", "playtimes"),
    ("photo", "photos"),
    ("cover", "covers"),
    ("location", "locations"),
    ("scan", "scans"),
    ("duplicate", "duplicates"),
)
# Never listed or restored. A cover is deleted with its title, replaced, or removed by a person,
# a removed flag means a person kept both records, and ratings, statuses and playing time are
# never deleted but with their title.
_HIDDEN: frozenset[Kind] = frozenset({"cover", "duplicate", "rating", "status", "playtime"})
_ALL_GROUPS = " UNION ALL ".join(
    f"SELECT deletion_id, deleted_at FROM {table} WHERE deleted_at IS NOT NULL"  # noqa: S608
    # A scan that became a title is done with; only a dismissed one can come back.
    + (" AND title_id IS NULL" if kind == "scan" else "")
    for kind, table in _ORDER
    if kind not in _HIDDEN
)


def _group(connection: sqlite3.Connection, deletion_id: str) -> list[tuple[Kind, Record]]:
    """What one delete removed, parents first."""
    found: list[tuple[Kind, Record]] = []
    for kind, table in _ORDER:
        rows = connection.execute(
            f"SELECT id FROM {table}"  # noqa: S608 - fixed table name
            " WHERE deletion_id = ? AND deleted_at IS NOT NULL ORDER BY created_at, rowid",
            (deletion_id,),
        ).fetchall()
        for row in rows:
            record = store.get(connection, kind, row[0])
            assert record is not None  # noqa: S101 - just selected
            found.append((kind, record))
    return found


def _person(connection: sqlite3.Connection, user_id: str) -> str:
    if user_id == SHARED:
        return "Shared"
    row = connection.execute("SELECT display_name FROM users WHERE id = ?", (user_id,)).fetchone()
    return "" if row is None else str(row[0])


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _describe(connection: sqlite3.Connection, group: list[tuple[Kind, Record]]) -> Record:
    kind, top = group[0]
    if kind == "location":
        return {"type": kind, "name": top["name"], "detail": "", "category": None}
    if kind == "scan":
        return {"type": kind, "name": top["code"], "detail": top["note"] or "", "category": None}
    detail = ""
    if kind == "title":
        kinds = [other for other, _ in group]
        parts = [
            _count(kinds.count(what), one, many)
            for what, one, many in (
                ("copy", "copy", "copies"),
                ("wishlist", "wishlist entry", "wishlist entries"),
                ("play", "play", "plays"),
            )
            if what in kinds
        ]
        title, detail = top, ", ".join(parts)
    elif kind == "play":
        found = store.get(connection, "title", top["title_id"])
        assert found is not None  # noqa: S101 - a child outlives its title only with it
        title, detail = found, f"Played {top['played_on']}"
    else:
        copy = store.get(connection, "copy", top["copy_id"]) if kind == "photo" else None
        owned = copy or top
        title_id = owned["title_id"]
        found = store.get(connection, "title", title_id)
        assert found is not None  # noqa: S101 - a child outlives its title only with it
        title = found
        detail = _person(connection, owned["user_id"] if kind == "wishlist" else owned["owner"])
    return {"type": kind, "name": title["name"], "detail": detail, "category": title["category"]}


def listing(connection: sqlite3.Connection, limit: int, offset: int) -> tuple[list[Record], int]:
    """One item per delete, newest first."""
    total = connection.execute(
        f"SELECT COUNT(DISTINCT deletion_id) FROM ({_ALL_GROUPS})"  # noqa: S608
    ).fetchone()[0]
    rows = connection.execute(
        "SELECT deletion_id, MAX(deleted_at) AS at"  # noqa: S608 - fixed fragments
        f" FROM ({_ALL_GROUPS}) GROUP BY deletion_id ORDER BY at DESC, deletion_id"
        " LIMIT ? OFFSET ?",
        (limit, offset),
    ).fetchall()
    items = []
    for row in rows:
        expires = datetime.fromisoformat(row["at"]) + KEPT
        items.append(
            {
                "deletion_id": row["deletion_id"],
                **_describe(connection, _group(connection, row["deletion_id"])),
                "deleted_at": row["at"],
                "expires_at": format_time(expires),
            }
        )
    return items, total


def _live(connection: sqlite3.Connection, kind: Kind, record_id: str) -> Record:
    record = store.get(connection, kind, record_id)
    if record is None or record["deleted_at"] is not None:
        raise api_error(409, "parent_deleted", "Restore what it belonged to first")
    return record


def restore(writer: Writer, deletion_id: str) -> Record:
    """Bring a whole group back, or none of it."""
    connection = writer.connection
    group = _group(connection, deletion_id)
    if not group or group[0][0] in _HIDDEN or group[0][1].get("title_id") and group[0][0] == "scan":
        raise api_error(404, "not_found", "There is nothing like that in the bin")
    top_kind, top = group[0]
    if top_kind == "wishlist" and top["user_id"] != writer.user.id:
        raise api_error(403, "not_your_list", "Only the person whose list this is can do that")
    title_id: str | None = None
    title: Record | None = None
    restored = []
    for kind, record in group:
        changes: Record = {}
        if kind == "title":
            title_id = record["id"]
        elif kind == "copy":
            title_id = _live(connection, "title", record["title_id"])["id"]
            place = record["location_id"]
            if place is not None:
                location = store.get(connection, "location", place)
                if location is None or location["deleted_at"] is not None:
                    changes = {"location_id": None}
        elif kind == "wishlist":
            title_id = _live(connection, "title", record["title_id"])["id"]
            if store.on_list(connection, record["title_id"], record["user_id"]):
                raise api_error(409, "already_on_list", "That is already on the list again")
        elif kind == "photo":
            title_id = _live(connection, "copy", record["copy_id"])["title_id"]
        elif kind in ("play", "rating", "status", "playtime"):
            title_id = _live(connection, "title", record["title_id"])["id"]
        elif kind == "cover":
            title_id = _live(connection, "title", record["title_id"])["id"]
        elif kind == "location" and store.location_named(
            connection, record["name"], besides=record["id"]
        ):
            raise api_error(409, "name_taken", "A location already has that name")
        after = writer.restore(kind, record, changes)
        if kind == "title":
            title = after
        restored.append({"type": kind, "id": record["id"]})
    # A cover still being fetched when the title was deleted is asked for again.
    if title is not None and store.live_cover(connection, title["id"]) is None:
        category = writer.registry.get(title["category"])
        if category is not None:
            covers.request(writer, category, None, title)
    return {"title_id": title_id, "restored": restored}


def purge(database: Database, photos: PhotoStore, stored: PhotoStore, now: datetime) -> int:
    """Remove for good what was deleted more than 30 days ago. History stays."""
    cutoff = format_time(now - KEPT)
    old = "deleted_at IS NOT NULL AND deleted_at < ?"
    with database.write() as connection:
        gone: dict[Kind, list[str]] = {
            kind: [
                row[0]
                for row in connection.execute(
                    f"SELECT id FROM {table} WHERE {old}",  # noqa: S608 - fixed names
                    (cutoff,),
                )
            ]
            for kind, table in _ORDER
        }

        def run(sql: str, kind: Kind) -> None:
            connection.executemany(sql, [(record_id,) for record_id in gone[kind]])

        run("DELETE FROM wishlist_marks WHERE entry_id = ?", "wishlist")
        run("DELETE FROM title_search WHERE title_id = ?", "title")
        run("DELETE FROM photos WHERE id = ?", "photo")
        run("DELETE FROM covers WHERE id = ?", "cover")
        run("DELETE FROM cover_jobs WHERE title_id = ?", "title")
        run("DELETE FROM cover_refusals WHERE title_id = ?", "title")
        run("DELETE FROM wishlist_entries WHERE id = ?", "wishlist")
        run("DELETE FROM copies WHERE id = ?", "copy")
        run("DELETE FROM title_barcodes WHERE title_id = ?", "title")
        run("DELETE FROM title_keys WHERE title_id = ?", "title")
        run("DELETE FROM plays WHERE id = ?", "play")
        run("DELETE FROM ratings WHERE id = ?", "rating")
        run("DELETE FROM statuses WHERE id = ?", "status")
        run("DELETE FROM playtimes WHERE id = ?", "playtime")
        run("DELETE FROM match_jobs WHERE title_id = ?", "title")
        run("DELETE FROM titles WHERE id = ?", "title")
        run("UPDATE copies SET location_id = NULL WHERE location_id = ?", "location")
        run("DELETE FROM locations WHERE id = ?", "location")
        run("DELETE FROM scans WHERE id = ?", "scan")
        run("DELETE FROM duplicates WHERE id = ?", "duplicate")
        # The last item in the feed is the deletion, which other devices still need.
        for kind, ids in gone.items():
            connection.executemany(
                "DELETE FROM changes WHERE entity_type = :kind AND entity_id = :id AND seq <"
                " (SELECT MAX(seq) FROM changes WHERE entity_type = :kind AND entity_id = :id)",
                [{"kind": kind, "id": record_id} for record_id in ids],
            )
    with FILES_LOCK:
        for photo_id in gone["photo"]:
            photos.remove(photo_id)
        for cover_id in gone["cover"]:
            stored.remove(cover_id)
    return sum(len(ids) for ids in gone.values())
