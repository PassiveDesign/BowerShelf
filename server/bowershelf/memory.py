"""What each barcode turned out to be, so that the next scan of it asks nobody."""

import sqlite3

from bowershelf import store
from bowershelf.categories.registry import Registry
from bowershelf.db import Database
from bowershelf.store import Record

MOST = 20


def _source(registry: Registry, title: Record) -> tuple[str | None, str | None]:
    """The lookup and the vendor's id that the details came from."""
    category = registry.get(title["category"])
    for spec in category.lookups if category else ():
        if spec.ref is not None and (ref := spec.ref(title["details"])) is not None:
            return spec.key, ref
    return None, None


def remember(connection: sqlite3.Connection, registry: Registry, title_id: str) -> None:
    """Keep what a live title says about its barcodes. A deleted one keeps what it said."""
    title = store.get(connection, "title", title_id)
    if title is None or title["deleted_at"] is not None:
        return
    connection.execute("DELETE FROM barcode_memory WHERE title_id = ?", (title_id,))
    lookup, ref = _source(registry, title)
    connection.executemany(
        "INSERT INTO barcode_memory (code, title_id, category, name, lookup, ref, confirmed_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (code, title_id, title["category"], title["name"], lookup, ref, title["updated_at"])
            for code in title["barcodes"]
        ],
    )


def recall(connection: sqlite3.Connection, code: str) -> list[Record]:
    """What this code has been, newest first. ``title_id`` is there while the title is."""
    rows = connection.execute(
        "SELECT m.category, m.name, m.lookup, m.ref, t.id AS live FROM barcode_memory m"
        " LEFT JOIN titles t ON t.id = m.title_id AND t.deleted_at IS NULL"
        " WHERE m.code = ? ORDER BY m.confirmed_at DESC, t.id IS NULL, m.title_id",
        (code,),
    )
    found: dict[tuple[str, str, str | None, str | None], Record] = {}
    for row in rows:
        key = (row["category"], row["name"], row["lookup"], row["ref"])
        item = found.setdefault(
            key,
            {
                "category": row["category"],
                "name": row["name"],
                "lookup": row["lookup"],
                "ref": row["ref"],
                "title_id": row["live"],
            },
        )
        item["title_id"] = item["title_id"] or row["live"]
    return list(found.values())[:MOST]


def fill_missing(database: Database, registry: Registry) -> None:
    """Remember the barcodes of titles saved before there was a memory."""
    with database.write() as connection:
        missing = connection.execute(
            "SELECT DISTINCT t.id FROM titles t JOIN title_barcodes b ON b.title_id = t.id"
            " WHERE t.deleted_at IS NULL"
            " AND t.id NOT IN (SELECT title_id FROM barcode_memory)"
        ).fetchall()
        for row in missing:
            remember(connection, registry, row[0])
