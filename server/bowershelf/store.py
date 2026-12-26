"""All SQL for the records people edit.

Records go in and come out in their public API form. Values are always bound;
the only text placed into SQL comes from the fixed tables in this module.
"""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

Kind = Literal["title", "copy", "location", "photo", "wishlist"]
Record = dict[str, Any]

SHARED = "shared"

_TABLES: dict[Kind, str] = {
    "title": "titles",
    "copy": "copies",
    "location": "locations",
    "photo": "photos",
    "wishlist": "wishlist_entries",
}
_STAMPS = ("version", "created_at", "updated_at", "deleted_at")
_COLUMNS: dict[Kind, tuple[str, ...]] = {
    "title": (
        "id",
        "category",
        "name",
        "year",
        "details",
        "details_version",
        "cover_photo_id",
        *_STAMPS,
    ),
    "copy": (
        "id",
        "title_id",
        "owner_id",
        "location_id",
        "quantity",
        "price_cents",
        "currency",
        "purchase_date",
        "bought_from",
        "notes",
        "details",
        "details_version",
        *_STAMPS,
    ),
    "location": ("id", "name", *_STAMPS),
    "photo": ("id", "copy_id", "width", "height", *_STAMPS),
    "wishlist": (
        "id",
        "title_id",
        "user_id",
        "priority",
        "target_price_cents",
        "currency",
        "link",
        "notes",
        *_STAMPS,
    ),
}
_CORE_SORTS = {"name": "t.name COLLATE NOCASE", "created_at": "t.created_at"}


def _to_row(kind: Kind, record: Record) -> list[Any]:
    values = dict(record)
    if kind == "copy":
        owner = values.pop("owner")
        values["owner_id"] = None if owner == SHARED else owner
    if "details" in values:
        values["details"] = json.dumps(values["details"], ensure_ascii=False)
    return [values[column] for column in _COLUMNS[kind]]


def _from_row(connection: sqlite3.Connection, kind: Kind, row: sqlite3.Row) -> Record:
    record: Record = {column: row[column] for column in _COLUMNS[kind]}
    if "details" in record:
        record["details"] = json.loads(record["details"])
    if kind == "copy":
        record["owner"] = record.pop("owner_id") or SHARED
    if kind == "title":
        codes = connection.execute(
            "SELECT code FROM title_barcodes WHERE title_id = ? ORDER BY code", (record["id"],)
        )
        record["barcodes"] = [code[0] for code in codes]
    return record


def get(connection: sqlite3.Connection, kind: Kind, record_id: str) -> Record | None:
    """One record, deleted or not."""
    row = connection.execute(
        f"SELECT * FROM {_TABLES[kind]} WHERE id = ?",  # noqa: S608 - fixed table name
        (record_id,),
    ).fetchone()
    return None if row is None else _from_row(connection, kind, row)


def _set_barcodes(connection: sqlite3.Connection, title_id: str, codes: Sequence[str]) -> None:
    connection.execute("DELETE FROM title_barcodes WHERE title_id = ?", (title_id,))
    connection.executemany(
        "INSERT INTO title_barcodes (title_id, code) VALUES (?, ?)",
        [(title_id, code) for code in codes],
    )


def insert(connection: sqlite3.Connection, kind: Kind, record: Record) -> None:
    columns = _COLUMNS[kind]
    connection.execute(
        f"INSERT INTO {_TABLES[kind]} ({', '.join(columns)})"  # noqa: S608 - fixed names
        f" VALUES ({', '.join('?' * len(columns))})",
        _to_row(kind, record),
    )
    if kind == "title":
        _set_barcodes(connection, record["id"], record["barcodes"])


def update(connection: sqlite3.Connection, kind: Kind, record: Record) -> None:
    columns = _COLUMNS[kind]
    connection.execute(
        f"UPDATE {_TABLES[kind]} SET {', '.join(f'{name} = ?' for name in columns)}"  # noqa: S608
        " WHERE id = ?",
        [*_to_row(kind, record), record["id"]],
    )
    if kind == "title":
        _set_barcodes(connection, record["id"], record["barcodes"])


def set_deletion(
    connection: sqlite3.Connection, kind: Kind, record_id: str, deletion_id: str | None
) -> None:
    """Which delete removed a record. It is not part of the record's public form."""
    connection.execute(
        f"UPDATE {_TABLES[kind]} SET deletion_id = ? WHERE id = ?",  # noqa: S608 - fixed name
        (deletion_id, record_id),
    )


def user_exists(connection: sqlite3.Connection, user_id: str) -> bool:
    return connection.execute("SELECT 1 FROM users WHERE id = ?", (user_id,)).fetchone() is not None


def live_copies(connection: sqlite3.Connection, title_id: str) -> list[Record]:
    rows = connection.execute(
        "SELECT * FROM copies WHERE title_id = ? AND deleted_at IS NULL ORDER BY created_at, id",
        (title_id,),
    ).fetchall()
    return [_from_row(connection, "copy", row) for row in rows]


def location_in_use(connection: sqlite3.Connection, location_id: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM copies WHERE location_id = ? AND deleted_at IS NULL LIMIT 1",
        (location_id,),
    ).fetchone()
    return row is not None


def location_named(connection: sqlite3.Connection, name: str, *, besides: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM locations WHERE name = ? COLLATE NOCASE AND deleted_at IS NULL AND id <> ?",
        (name, besides),
    ).fetchone()
    return row is not None


def list_locations(connection: sqlite3.Connection) -> list[Record]:
    rows = connection.execute(
        "SELECT * FROM locations WHERE deleted_at IS NULL ORDER BY name COLLATE NOCASE, id"
    ).fetchall()
    return [_from_row(connection, "location", row) for row in rows]


def history(connection: sqlite3.Connection, entity_type: str, entity_id: str) -> list[Record]:
    rows = connection.execute(
        "SELECT at, user_id, action, version, fields FROM history"
        " WHERE entity_type = ? AND entity_id = ? ORDER BY id DESC",
        (entity_type, entity_id),
    ).fetchall()
    return [{**dict(row), "fields": json.loads(row["fields"])} for row in rows]


@dataclass(frozen=True)
class DetailFilter:
    scope: Literal["title", "copy"]
    path: str
    value: str


@dataclass(frozen=True)
class TitleQuery:
    category: str | None = None
    barcode: str | None = None
    owner: str | None = None
    location_id: str | None = None
    filters: tuple[DetailFilter, ...] = ()
    sort: str = "name"  # a core sort, or ignored when sort_path is set
    sort_path: str | None = None  # a field of the title details
    descending: bool = False
    limit: int = 50
    offset: int = 0


def _where(query: TitleQuery) -> tuple[str, list[Any]]:
    clauses = ["t.deleted_at IS NULL"]
    values: list[Any] = []
    copy_of_title = "SELECT 1 FROM copies c WHERE c.title_id = t.id AND c.deleted_at IS NULL"
    if query.category is not None:
        clauses.append("t.category = ?")
        values.append(query.category)
    if query.barcode is not None:
        clauses.append(
            "EXISTS (SELECT 1 FROM title_barcodes b WHERE b.title_id = t.id AND b.code = ?)"
        )
        values.append(query.barcode)
    if query.owner == SHARED:
        clauses.append(f"EXISTS ({copy_of_title} AND c.owner_id IS NULL)")
    elif query.owner is not None:
        clauses.append(f"EXISTS ({copy_of_title} AND c.owner_id = ?)")
        values.append(query.owner)
    if query.location_id is not None:
        clauses.append(f"EXISTS ({copy_of_title} AND c.location_id = ?)")
        values.append(query.location_id)
    for item in query.filters:
        # json_each handles both a single value and a list.
        if item.scope == "title":
            clauses.append(
                "EXISTS (SELECT 1 FROM json_each(t.details, ?) WHERE CAST(value AS TEXT) = ?)"
            )
        else:
            clauses.append(
                "EXISTS (SELECT 1 FROM copies c, json_each(c.details, ?) j"
                " WHERE c.title_id = t.id AND c.deleted_at IS NULL AND CAST(j.value AS TEXT) = ?)"
            )
        values += [f"$.{item.path}", item.value]
    return " AND ".join(clauses), values


def _order(query: TitleQuery) -> tuple[str, list[Any]]:
    direction = "DESC" if query.descending else "ASC"
    if query.sort_path is not None:
        return f"json_extract(t.details, ?) COLLATE NOCASE {direction}, t.id", [
            f"$.{query.sort_path}"
        ]
    if query.sort == "price":
        # The cheapest live copy, whatever other filters are active. No currency conversion.
        return f"p IS NULL, p {direction}, t.id", []
    if query.sort == "year":
        return f"t.year IS NULL, t.year {direction}, t.id", []
    return f"{_CORE_SORTS[query.sort]} {direction}, t.id", []


def find_titles(connection: sqlite3.Connection, query: TitleQuery) -> tuple[list[Record], int]:
    where, values = _where(query)
    order, order_values = _order(query)
    total = connection.execute(
        f"SELECT COUNT(*) FROM titles t WHERE {where}",  # noqa: S608 - fixed fragments
        values,
    ).fetchone()[0]
    rows = connection.execute(
        "SELECT t.*, (SELECT MIN(price_cents) FROM copies"  # noqa: S608 - fixed fragments
        " WHERE title_id = t.id AND deleted_at IS NULL) AS p"
        f" FROM titles t WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?",
        [*values, *order_values, query.limit, query.offset],
    ).fetchall()
    return [_from_row(connection, "title", row) for row in rows], total
