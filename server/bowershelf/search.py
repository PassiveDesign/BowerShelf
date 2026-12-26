"""Text search: one folded string per title, matched term by term.

Folding drops accents and case in any script. Matching is a plain substring test, so
one- and two-letter terms work and no character is special.
"""

import re
import sqlite3
import unicodedata

from bowershelf import store
from bowershelf.categories.registry import Registry
from bowershelf.db import Database

MAX_TERMS = 10
_BARCODE = re.compile(r"[0-9]{8,13}")


def fold(text: str) -> str:
    """Text without accents or case."""
    parts = unicodedata.normalize("NFKD", text)
    return "".join(c for c in parts if not unicodedata.combining(c)).casefold()


def terms(query: str) -> tuple[str, ...]:
    """What must all be found. Something shaped like a barcode is one term."""
    compact = query.replace(" ", "").replace("-", "")
    if _BARCODE.fullmatch(compact):
        return (compact,)
    return tuple(fold(query).split()[:MAX_TERMS])


def reindex(connection: sqlite3.Connection, registry: Registry, title_id: str) -> None:
    """Rebuild one title's search text, or drop it when the title is deleted."""
    title = store.get(connection, "title", title_id)
    if title is None or title["deleted_at"] is not None:
        connection.execute("DELETE FROM title_search WHERE title_id = ?", (title_id,))
        return
    category = registry.get(title["category"])
    texts = [title["name"]]
    for field in category.people if category else ():
        value = title["details"].get(field)
        texts += value if isinstance(value, list) else [value]
    texts += title["barcodes"]
    notes = connection.execute(
        "SELECT notes FROM copies WHERE title_id = :id AND deleted_at IS NULL"
        " UNION ALL "
        "SELECT notes FROM wishlist_entries WHERE title_id = :id AND deleted_at IS NULL",
        {"id": title_id},
    )
    texts += [row[0] for row in notes]
    connection.execute(
        "INSERT OR REPLACE INTO title_search (title_id, text) VALUES (?, ?)",
        (title_id, fold("\n".join(str(text) for text in texts if text))),
    )


def fill_missing(database: Database, registry: Registry) -> None:
    """Index titles saved before there was a search table."""
    with database.write() as connection:
        missing = connection.execute(
            "SELECT id FROM titles WHERE deleted_at IS NULL"
            " AND id NOT IN (SELECT title_id FROM title_search)"
        ).fetchall()
        for row in missing:
            reindex(connection, registry, row[0])
