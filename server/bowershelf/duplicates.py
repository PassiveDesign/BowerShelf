"""Which titles may be the same thing. Nothing here changes or merges a record.

Two rules:

1. When both titles have identities (a vendor's id, say), they are the same only if they
   share one. Two editions with different ids are never flagged, even with one barcode.
2. Otherwise they are the same with a shared barcode, or with the same name and creators,
   ignoring accents and case.

``title_keys`` holds each title's identities and its name, so that only titles that could
match are read. A change to a category's ``identities`` or ``people`` therefore needs a
migration that empties ``title_keys``: it is filled again at the next start.
"""

import hashlib
import json
import sqlite3

from bowershelf import store
from bowershelf.categories.contract import Category
from bowershelf.categories.registry import Registry
from bowershelf.db import Database
from bowershelf.search import fold
from bowershelf.store import Record


def _identities(category: Category, title: Record) -> set[str]:
    return set(category.identities(title["details"])) if category.identities else set()


def _named(category: Category, title: Record) -> tuple[str, tuple[str, ...]]:
    """The folded name and creators."""
    people: list[str] = []
    for field in category.people:
        value = title["details"].get(field)
        people += [
            fold(str(item)) for item in (value if isinstance(value, list) else [value]) if item
        ]
    return fold(title["name"]), tuple(sorted(people))


def keys(category: Category, title: Record) -> set[str]:
    """What this title can be found by, apart from its barcodes."""
    named = hashlib.sha256(json.dumps(_named(category, title)).encode()).hexdigest()
    found = {f"{category.key}|id|{identity}" for identity in _identities(category, title)}
    return found | {f"{category.key}|name|{named}"}


def reindex(connection: sqlite3.Connection, registry: Registry, title_id: str) -> None:
    """Replace a title's keys. A deleted one, or one of an unknown category, has none."""
    connection.execute("DELETE FROM title_keys WHERE title_id = ?", (title_id,))
    title = store.get(connection, "title", title_id)
    if title is None or title["deleted_at"] is not None:
        return
    category = registry.get(title["category"])
    if category is None:
        return
    connection.executemany(
        "INSERT INTO title_keys (title_id, key) VALUES (?, ?)",
        [(title_id, key) for key in keys(category, title)],
    )


def fill_missing(database: Database, registry: Registry) -> None:
    """Index the titles saved before there was an index."""
    with database.write() as connection:
        missing = connection.execute(
            "SELECT id, category FROM titles WHERE deleted_at IS NULL"
            " AND id NOT IN (SELECT title_id FROM title_keys)"
        ).fetchall()
        for row in missing:
            if registry.get(row["category"]) is not None:
                reindex(connection, registry, row["id"])


def same_titles(connection: sqlite3.Connection, category: Category, title: Record) -> list[str]:
    """The other live titles of the category that may be this one, oldest first."""
    # Two titles the rules call the same share a key or a barcode, so no other is read.
    # The "+" keeps SQLite from walking the whole category instead.
    rows = connection.execute(
        "SELECT id FROM titles WHERE +category = ? AND deleted_at IS NULL AND id <> ?"
        " AND id IN (SELECT title_id FROM title_keys WHERE key IN (SELECT value FROM json_each(?))"
        " UNION SELECT title_id FROM title_barcodes WHERE code IN (SELECT value FROM json_each(?)))"
        " ORDER BY created_at, id",
        (
            category.key,
            title["id"],
            json.dumps(sorted(keys(category, title))),
            json.dumps(title["barcodes"]),
        ),
    ).fetchall()
    ids, codes, named = (
        _identities(category, title),
        set(title["barcodes"]),
        _named(category, title),
    )
    found = []
    for row in rows:
        other = store.get(connection, "title", row[0])
        assert other is not None  # noqa: S101 - just selected
        theirs = _identities(category, other)
        if ids and theirs:
            same = bool(ids & theirs)
        else:
            same = bool(codes & set(other["barcodes"])) or _named(category, other) == named
        if same:
            found.append(other["id"])
    return found
