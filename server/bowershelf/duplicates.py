"""Which titles may be the same thing. Nothing here changes or merges a record.

Two rules:

1. When both titles have identities (a vendor's id, say), they are the same only if they
   share one. Two editions with different ids are never flagged, even with one barcode.
2. Otherwise they are the same with a shared barcode, or with the same name and creators,
   ignoring accents and case.
"""

import sqlite3

from bowershelf import store
from bowershelf.categories.contract import Category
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


def same_titles(connection: sqlite3.Connection, category: Category, title: Record) -> list[str]:
    """The other live titles of the category that may be this one, oldest first."""
    rows = connection.execute(
        "SELECT id FROM titles WHERE category = ? AND deleted_at IS NULL AND id <> ?"
        " ORDER BY created_at, id",
        (category.key, title["id"]),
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
