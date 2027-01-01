"""All SQL for the records people edit.

Records go in and come out in their public API form. Values are always bound;
the only text placed into SQL comes from the fixed tables in this module.
"""

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any, Literal

Kind = Literal[
    "title",
    "copy",
    "location",
    "photo",
    "wishlist",
    "cover",
    "scan",
    "duplicate",
    "play",
    "rating",
    "status",
    "playtime",
]
Record = dict[str, Any]

SHARED = "shared"
ALBUM = ":album"  # ends the source of a cover that is the album's, not this release's

_TABLES: dict[Kind, str] = {
    "title": "titles",
    "copy": "copies",
    "location": "locations",
    "photo": "photos",
    "wishlist": "wishlist_entries",
    "cover": "covers",
    "scan": "scans",
    "duplicate": "duplicates",
    "play": "plays",
    "rating": "ratings",
    "status": "statuses",
    "playtime": "playtimes",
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
    "cover": ("id", "title_id", "source", "ref", "width", "height", *_STAMPS),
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
    "scan": ("id", "user_id", "code", "owner_id", "note", "title_id", *_STAMPS),
    "duplicate": ("id", "kind", "first_id", "second_id", *_STAMPS),
    "play": ("id", "title_id", "played_on", "user_ids", "app", *_STAMPS),
    "rating": ("id", "title_id", "user_id", "half_stars", *_STAMPS),
    "status": ("id", "title_id", "user_id", "status", "set_at", *_STAMPS),
    "playtime": (
        "id",
        "title_id",
        "user_id",
        "source",
        "ref",
        "minutes",
        "last_played_on",
        "grew_at",
        *_STAMPS,
    ),
}
_OWNED: tuple[Kind, ...] = ("copy", "scan")  # "owner" is stored as owner_id
_CORE_SORTS = {"name": "t.name COLLATE NOCASE", "created_at": "t.created_at"}


def _to_row(kind: Kind, record: Record) -> list[Any]:
    values = dict(record)
    if kind in _OWNED:
        owner = values.pop("owner")
        values["owner_id"] = None if owner == SHARED else owner
    if "details" in values:
        values["details"] = json.dumps(values["details"], ensure_ascii=False)
    if "user_ids" in values:
        values["user_ids"] = json.dumps(sorted(values["user_ids"]))
    return [values[column] for column in _COLUMNS[kind]]


def _from_row(connection: sqlite3.Connection, kind: Kind, row: sqlite3.Row) -> Record:
    record: Record = {column: row[column] for column in _COLUMNS[kind]}
    if "details" in record:
        record["details"] = json.loads(record["details"])
    if "user_ids" in record:
        record["user_ids"] = json.loads(record["user_ids"])
    if kind in _OWNED:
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
        "SELECT at, user_id, action, version, fields, app FROM history"
        " WHERE entity_type = ? AND entity_id = ? ORDER BY id DESC",
        (entity_type, entity_id),
    ).fetchall()
    return [{**dict(row), "fields": json.loads(row["fields"])} for row in rows]


def seen_before(connection: sqlite3.Connection, entity_type: str, record_id: str) -> bool:
    """Whether this was ever written. History stays after a delete and after the purge."""
    row = connection.execute(
        "SELECT 1 FROM history WHERE entity_type = ? AND entity_id = ? LIMIT 1",
        (entity_type, record_id),
    ).fetchone()
    return row is not None


def live_plays(connection: sqlite3.Connection, title_id: str) -> list[Record]:
    """A title's plays, the newest first."""
    rows = connection.execute(
        "SELECT * FROM plays WHERE title_id = ? AND deleted_at IS NULL"
        " ORDER BY played_on DESC, created_at DESC, id DESC",
        (title_id,),
    ).fetchall()
    return [_from_row(connection, "play", row) for row in rows]


def list_plays(
    connection: sqlite3.Connection,
    title_id: str | None,
    limit: int,
    offset: int,
    *,
    category: str | None = None,
) -> tuple[list[Record], int]:
    """Plays of one title or of all, the newest first; of one category if it is named."""
    where, values = "deleted_at IS NULL", []
    if title_id is not None:
        where, values = where + " AND title_id = ?", [title_id]
    if category is not None:
        where += " AND title_id IN (SELECT id FROM titles WHERE category = ?)"
        values.append(category)
    total = connection.execute(f"SELECT COUNT(*) FROM plays WHERE {where}", values).fetchone()[0]  # noqa: S608
    rows = connection.execute(
        f"SELECT * FROM plays WHERE {where}"  # noqa: S608 - fixed fragments
        " ORDER BY played_on DESC, created_at DESC, id DESC LIMIT ? OFFSET ?",
        (*values, limit, offset),
    ).fetchall()
    return [_from_row(connection, "play", row) for row in rows], total


def owned(connection: sqlite3.Connection, title_id: str, *, ever: bool = False) -> bool:
    """Whether a title has a copy. ``ever``: one deleted since counts too."""
    if ever:  # from the table that outlives the purge
        query = "SELECT 1 FROM title_feed WHERE title_id = ? AND ever_owned = 1"
    else:
        query = "SELECT 1 FROM copies WHERE title_id = ? AND deleted_at IS NULL LIMIT 1"
    return connection.execute(query, (title_id,)).fetchone() is not None


def follow_title(connection: sqlite3.Connection, title_id: str, seq: int, *, owned: bool) -> None:
    """Keep a title's last change for programs, and that it had a copy once it had one."""
    connection.execute(
        "INSERT INTO title_feed (title_id, category, seq, ever_owned)"
        " SELECT id, category, ?, ? FROM titles WHERE id = ?"
        " ON CONFLICT (title_id) DO UPDATE SET seq = excluded.seq,"
        " ever_owned = MAX(title_feed.ever_owned, excluded.ever_owned)",
        (seq, owned, title_id),
    )


def set_app_key(connection: sqlite3.Connection, play_id: str, key_id: str) -> None:
    """Which key made a play. It is not part of the record's public form."""
    connection.execute("UPDATE plays SET app_key_id = ? WHERE id = ?", (key_id, play_id))


def app_keys_of(connection: sqlite3.Connection, play_ids: Sequence[str]) -> dict[str, str | None]:
    rows = connection.execute(
        "SELECT id, app_key_id FROM plays"  # noqa: S608 - only placeholders
        f" WHERE id IN ({_marks(play_ids)})",
        play_ids,
    )
    return {row["id"]: row["app_key_id"] for row in rows}


def ratings_of(connection: sqlite3.Connection, title_id: str) -> list[Record]:
    """Everybody's rating of a title, those taken back included."""
    rows = connection.execute(
        "SELECT * FROM ratings WHERE title_id = ? AND deleted_at IS NULL ORDER BY user_id",
        (title_id,),
    ).fetchall()
    return [_from_row(connection, "rating", row) for row in rows]


def statuses_of(connection: sqlite3.Connection, title_id: str) -> list[Record]:
    """Everybody's status of a title, those cleared included."""
    rows = connection.execute(
        "SELECT * FROM statuses WHERE title_id = ? AND deleted_at IS NULL ORDER BY user_id",
        (title_id,),
    ).fetchall()
    return [_from_row(connection, "status", row) for row in rows]


def playtimes_of(connection: sqlite3.Connection, title_id: str) -> list[Record]:
    """What services say about everybody's playing of a title."""
    rows = connection.execute(
        "SELECT * FROM playtimes WHERE title_id = ? AND deleted_at IS NULL"
        " ORDER BY user_id, source, ref",
        (title_id,),
    ).fetchall()
    return [_from_row(connection, "playtime", row) for row in rows]


def mine(
    connection: sqlite3.Connection,
    kind: Literal["rating", "status"],
    title_id: str,
    user_id: str,
) -> Record | None:
    """One person's rating or status of a title. There is at most one row, for ever."""
    row = connection.execute(
        f"SELECT * FROM {_TABLES[kind]} WHERE title_id = ? AND user_id = ?",  # noqa: S608
        (title_id, user_id),
    ).fetchone()
    return None if row is None else _from_row(connection, kind, row)


def live_scans(connection: sqlite3.Connection) -> list[Record]:
    """Barcodes waiting for details, oldest first."""
    rows = connection.execute(
        "SELECT * FROM scans WHERE deleted_at IS NULL ORDER BY created_at, id"
    ).fetchall()
    return [_from_row(connection, "scan", row) for row in rows]


def live_duplicates(connection: sqlite3.Connection) -> list[Record]:
    """Flags whose two records are both still there, oldest first."""
    both = " AND ".join(
        f"EXISTS (SELECT 1 FROM {{table}} r WHERE r.id = d.{column} AND r.deleted_at IS NULL)"  # noqa: S608
        for column in ("first_id", "second_id")
    )
    rows = connection.execute(
        "SELECT * FROM duplicates d WHERE d.deleted_at IS NULL AND"  # noqa: S608 - fixed names
        f" ((d.kind = 'title' AND {both.format(table='titles')})"
        f" OR (d.kind = 'copy' AND {both.format(table='copies')}))"
        " ORDER BY d.created_at, d.id"
    ).fetchall()
    return [_from_row(connection, "duplicate", row) for row in rows]


@dataclass(frozen=True)
class DetailFilter:
    scope: Literal["title", "copy"]
    path: str
    value: str
    match: Literal["equals", "spans", "at_most"] = "equals"  # see FilterSpec
    upper: str = ""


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
    terms: tuple[str, ...] = ()  # folded; each must be in the search text
    owned: bool | None = None  # whether there is a live copy
    wishlist: str | None = None  # "any", or the id of the person who wants it
    viewer: str = ""  # whose rating and status are asked about
    rated: int | None = None  # the viewer's rating is at least this many half stars
    status: str | None = None  # the viewer's status; "none": they have none


# When a title was last played, by anyone: a play recorded here, or a date a service gave.
# MAX of two is NULL if either is, so a missing one is "" until both have been compared.
_LAST_PLAYED = (
    "NULLIF(MAX("
    "COALESCE((SELECT MAX(pl.played_on) FROM plays pl"
    " WHERE pl.title_id = t.id AND pl.deleted_at IS NULL), ''),"
    " COALESCE((SELECT MAX(pt.last_played_on) FROM playtimes pt"
    " WHERE pt.title_id = t.id AND pt.deleted_at IS NULL), '')), '')"
)
# One person's rating of a title; the person is bound.
_RATING = (
    "(SELECT r.half_stars FROM ratings r"
    " WHERE r.title_id = t.id AND r.user_id = ? AND r.deleted_at IS NULL)"
)
_STATUS = (
    "SELECT 1 FROM statuses st WHERE st.title_id = t.id AND st.user_id = ?"
    " AND st.deleted_at IS NULL AND st.status IS NOT NULL"
)


def _copy_conditions(query: TitleQuery) -> tuple[list[str], list[Any]]:
    """What a single copy must meet, all at once."""
    clauses: list[str] = []
    values: list[Any] = []
    if query.owner == SHARED:
        clauses.append("c.owner_id IS NULL")
    elif query.owner is not None:
        clauses.append("c.owner_id = ?")
        values.append(query.owner)
    if query.location_id is not None:
        clauses.append("c.location_id = ?")
        values.append(query.location_id)
    for item in query.filters:
        if item.scope == "copy":
            clauses.append(
                "EXISTS (SELECT 1 FROM json_each(c.details, ?) WHERE CAST(value AS TEXT) = ?)"
            )
            values += [f"$.{item.path}", item.value]
    return clauses, values


def _fits(item: DetailFilter) -> tuple[str, list[Any]]:
    """Whether a title's numbers allow what is asked for; NULL where it does not say."""
    if item.match == "spans":
        low, high, number = f"$.{item.path}", f"$.{item.upper}", int(item.value)
        missing = "json_extract(t.details, ?) IS NULL OR json_extract(t.details, ?) IS NULL"
        within = "json_extract(t.details, ?) <= ? AND json_extract(t.details, ?) >= ?"
        return (
            f"CASE WHEN {missing} THEN NULL ELSE {within} END",
            [low, high, low, number, high, number],
        )
    return "json_extract(t.details, ?) <= ?", [f"$.{item.path}", int(item.value)]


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
    copy_clauses, copy_values = _copy_conditions(query)
    if copy_clauses:
        clauses.append(f"EXISTS ({copy_of_title} AND {' AND '.join(copy_clauses)})")
        values += copy_values
    for item in query.filters:
        # json_each handles both a single value and a list.
        if item.scope == "title" and item.match != "equals":
            fits, bound = _fits(item)
            clauses.append(fits)
            values += bound
        elif item.scope == "title":
            clauses.append(
                "EXISTS (SELECT 1 FROM json_each(t.details, ?) WHERE CAST(value AS TEXT) = ?)"
            )
            values += [f"$.{item.path}", item.value]
    if query.owned is not None:
        clauses.append(f"{'' if query.owned else 'NOT '}EXISTS ({copy_of_title})")
    if query.wishlist is not None:
        entry = "SELECT 1 FROM wishlist_entries w WHERE w.title_id = t.id AND w.deleted_at IS NULL"
        if query.wishlist != "any":
            entry += " AND w.user_id = ?"
            values.append(query.wishlist)
        clauses.append(f"EXISTS ({entry})")
    if query.rated is not None:
        clauses.append(f"{_RATING} >= ?")
        values += [query.viewer, query.rated]
    if query.status == "none":
        clauses.append(f"NOT EXISTS ({_STATUS})")
        values.append(query.viewer)
    elif query.status is not None:
        clauses.append(f"EXISTS ({_STATUS} AND st.status = ?)")
        values += [query.viewer, query.status]
    for term in query.terms:
        clauses.append(
            "EXISTS (SELECT 1 FROM title_search s WHERE s.title_id = t.id AND instr(s.text, ?) > 0)"
        )
        values.append(term)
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
    if query.sort == "last_played":
        # Never played is longest ago: SQLite puts NULL first going up and last going down.
        return f"{_LAST_PLAYED} {direction}, t.id", []
    if query.sort == "rating":
        return f"{_RATING} IS NULL, {_RATING} {direction}, t.id", [query.viewer, query.viewer]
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


# Whether a title has a detail that keeps it from ever being picked.
_APART = "EXISTS (SELECT 1 FROM json_each(t.details, ?) WHERE value IS NOT NULL AND value <> '')"


def pickable(
    connection: sqlite3.Connection, query: TitleQuery, leaves_out: str
) -> tuple[list[str], list[str | None], int, int]:
    """What can be picked and when each was last played, how many lack what a filter
    needs, and how many are left out.
    """
    ranges = [item for item in query.filters if item.match != "equals"]
    rest = tuple(item for item in query.filters if item.match == "equals")
    where, values = _where(replace(query, filters=rest))
    columns = ["t.id", _LAST_PLAYED]
    asked: list[Any] = []
    if leaves_out:
        columns.append(_APART)
        asked.append(f"$.{leaves_out}")
    else:
        columns.append("0")
    for item in ranges:
        fits, bound = _fits(item)
        columns.append(fits)
        asked += bound
    ids: list[str] = []
    last_played: list[str | None] = []
    skipped = left_out = 0
    for title_id, played, apart, *fits in connection.execute(
        f"SELECT {', '.join(columns)} FROM titles t WHERE {where} ORDER BY t.id",  # noqa: S608
        [*asked, *values],
    ):
        if 0 in fits:
            continue
        lacking = None in fits
        if apart:
            left_out += not lacking
        elif lacking:
            skipped += 1
        else:
            ids.append(title_id)
            last_played.append(played)
    return ids, last_played, skipped, left_out


def unsorted(
    connection: sqlite3.Connection, query: TitleQuery, unplayed: str | None
) -> tuple[list[str], list[str]]:
    """The owned titles that the viewer has given no status, by name; and those they call
    by the status for "not played yet" but have played since they said so: a play recorded
    after it, or a service's figures that grew after it.
    """

    def found(extra: str, bound: list[Any], **changes: Any) -> list[str]:
        where, values = _where(replace(query, owned=True, **changes))
        rows = connection.execute(
            f"SELECT t.id FROM titles t WHERE {where}{extra}"  # noqa: S608 - fixed fragments
            f" ORDER BY {_CORE_SORTS['name']}, t.id",
            [*values, *bound],
        )
        return [row[0] for row in rows]

    ids = found("", [], status="none")
    if unplayed is None:
        return ids, []
    since = (
        " AND EXISTS (SELECT 1 FROM statuses st"
        " WHERE st.title_id = t.id AND st.user_id = ? AND st.status = ?"
        " AND st.deleted_at IS NULL AND ("
        "EXISTS (SELECT 1 FROM plays pl WHERE pl.title_id = st.title_id"
        " AND pl.deleted_at IS NULL AND pl.created_at > st.set_at"
        " AND EXISTS (SELECT 1 FROM json_each(pl.user_ids) WHERE value = st.user_id))"
        " OR EXISTS (SELECT 1 FROM playtimes pt WHERE pt.title_id = st.title_id"
        " AND pt.user_id = st.user_id AND pt.deleted_at IS NULL AND pt.grew_at > st.set_at)))"
    )
    return ids, found(since, [query.viewer, unplayed], status=None)


def offers(
    connection: sqlite3.Connection,
    category: str,
    filters: Sequence[tuple[str, Literal["title", "copy"], str]],  # key, scope, path
    leaves_out: str,
) -> Record:
    """What the owned titles that can be picked have to narrow them by, in text order."""
    titles = "titles t JOIN copies c ON c.title_id = t.id AND c.deleted_at IS NULL"
    where, values = "t.category = ? AND t.deleted_at IS NULL", [category]
    if leaves_out:
        where += f" AND NOT {_APART}"
        values.append(f"$.{leaves_out}")

    def listed(value: str, source: str, *bound: str) -> list[str]:
        rows = connection.execute(
            f"SELECT DISTINCT {value} FROM {source} WHERE {where}"  # noqa: S608 - fixed fragments
            f" AND {value} IS NOT NULL ORDER BY 1",
            [*bound, *values],
        )
        return [row[0] for row in rows]

    found = {}
    for key, scope, path in filters:
        details = "t.details" if scope == "title" else "c.details"
        source = f"{titles}, json_each({details}, ?) j"
        found[key] = listed("CAST(j.value AS TEXT)", source, f"$.{path}")
    return {
        "owners": listed(f"COALESCE(c.owner_id, '{SHARED}')", titles),
        "location_ids": listed("c.location_id", titles),
        "filters": found,
    }


def changed_titles(
    connection: sqlite3.Connection, category: str, after: int, limit: int
) -> list[sqlite3.Row]:
    """Titles of a category that ever had a copy and changed after a number of the feed, in the
    order of the change. One that is deleted or purged is ``gone``.
    """
    return connection.execute(
        "SELECT f.title_id, f.seq, t.name, t.year, t.details, t.version,"
        " t.id IS NULL OR t.deleted_at IS NOT NULL AS gone,"
        " EXISTS (SELECT 1 FROM copies c WHERE c.title_id = f.title_id AND c.deleted_at IS NULL)"
        " AS owned,"
        " (SELECT v.id FROM covers v WHERE v.title_id = f.title_id AND v.deleted_at IS NULL)"
        " AS cover"
        " FROM title_feed f LEFT JOIN titles t ON t.id = f.title_id"
        " WHERE f.category = ? AND f.ever_owned = 1 AND f.seq > ? ORDER BY f.seq LIMIT ?",
        (category, after, limit),
    ).fetchall()


def changed_people(connection: sqlite3.Connection, after: int, limit: int) -> list[sqlite3.Row]:
    """People who changed after a number of the feed, in the order of the change."""
    return connection.execute(
        "SELECT u.id, u.display_name, MAX(c.seq) AS seq FROM users u"
        " JOIN changes c ON c.entity_type = 'user' AND c.entity_id = u.id"
        " GROUP BY u.id HAVING MAX(c.seq) > ? ORDER BY seq LIMIT ?",
        (after, limit),
    ).fetchall()


def _marks(items: Sequence[str]) -> str:
    return ", ".join("?" * len(items))


def _stored_cover(cover_id: str, source: str) -> Record:
    return {
        "type": "cover",
        "id": cover_id,
        "source": source.removesuffix(ALBUM),
        "album": source.endswith(ALBUM),
    }


def summaries(connection: sqlite3.Connection, title_ids: Sequence[str]) -> dict[str, Record]:
    """What a list row shows about each title: one query per table for the whole page."""
    found: dict[str, Record] = {
        title_id: {
            "copies": 0,
            "quantity": 0,
            "owners": [],
            "location_ids": [],
            "lowest_price": None,
            "wanted_by": [],
            "cover": None,
            "last_played": None,
            "ratings": [],
            "statuses": [],
        }
        for title_id in title_ids
    }
    ids = list(found)
    if not ids:
        return found
    for row in connection.execute(
        "SELECT title_id, owner_id, location_id, quantity, price_cents, currency FROM copies"  # noqa: S608
        f" WHERE deleted_at IS NULL AND title_id IN ({_marks(ids)}) ORDER BY created_at, id",
        ids,
    ):
        summary = found[row["title_id"]]
        summary["copies"] += 1
        summary["quantity"] += row["quantity"]
        owner = row["owner_id"] or SHARED
        if owner not in summary["owners"]:
            summary["owners"].append(owner)
        place = row["location_id"]
        if place is not None and place not in summary["location_ids"]:
            summary["location_ids"].append(place)
        cents, lowest = row["price_cents"], summary["lowest_price"]
        if cents is not None and (lowest is None or cents < lowest["cents"]):
            summary["lowest_price"] = {"cents": cents, "currency": row["currency"]}
    for row in connection.execute(
        "SELECT title_id, user_id FROM wishlist_entries"  # noqa: S608 - only placeholders
        f" WHERE deleted_at IS NULL AND title_id IN ({_marks(ids)}) ORDER BY created_at, id",
        ids,
    ):
        found[row["title_id"]]["wanted_by"].append(row["user_id"])
    for row in connection.execute(
        "SELECT title_id, MAX(day) AS day FROM ("  # noqa: S608 - only placeholders
        "SELECT title_id, played_on AS day FROM plays"
        f" WHERE deleted_at IS NULL AND title_id IN ({_marks(ids)})"
        " UNION ALL SELECT title_id, last_played_on FROM playtimes"
        f" WHERE deleted_at IS NULL AND title_id IN ({_marks(ids)})"
        ") GROUP BY title_id",
        [*ids, *ids],
    ):
        found[row["title_id"]]["last_played"] = row["day"]
    for table, column, name in (
        ("ratings", "half_stars", "ratings"),
        ("statuses", "status", "statuses"),
    ):
        for row in connection.execute(
            f"SELECT title_id, user_id, {column} AS value FROM {table}"  # noqa: S608 - fixed names
            f" WHERE deleted_at IS NULL AND {column} IS NOT NULL AND title_id IN ({_marks(ids)})"
            " ORDER BY user_id",
            ids,
        ):
            found[row["title_id"]][name].append({"user_id": row["user_id"], column: row["value"]})
    photos: dict[str, list[str]] = {}
    for row in connection.execute(
        "SELECT c.title_id, p.id FROM photos p JOIN copies c ON c.id = p.copy_id"  # noqa: S608
        " WHERE p.deleted_at IS NULL AND c.deleted_at IS NULL"
        f" AND c.title_id IN ({_marks(ids)}) ORDER BY p.created_at, p.rowid",
        ids,
    ):
        photos.setdefault(row["title_id"], []).append(row["id"])
    stored = {
        row["title_id"]: _stored_cover(row["id"], row["source"])
        for row in connection.execute(
            "SELECT id, title_id, source FROM covers"  # noqa: S608 - only placeholders
            f" WHERE deleted_at IS NULL AND title_id IN ({_marks(ids)})",
            ids,
        )
    }
    for row in connection.execute(
        f"SELECT id, cover_photo_id FROM titles WHERE id IN ({_marks(ids)})",  # noqa: S608
        ids,
    ):
        live = photos.get(row["id"], [])
        chosen = row["cover_photo_id"]
        # The chosen photo, then the vendor's picture, then the oldest photo.
        cover: Record | None = None
        if chosen in live:
            cover = {"type": "photo", "id": chosen}
        elif row["id"] in stored:
            cover = stored[row["id"]]
        elif live:
            cover = {"type": "photo", "id": live[0]}
        found[row["id"]]["cover"] = cover
    return found


def live_cover(connection: sqlite3.Connection, title_id: str) -> Record | None:
    """The vendor's picture stored for a title, if it has one."""
    row = connection.execute(
        "SELECT * FROM covers WHERE title_id = ? AND deleted_at IS NULL", (title_id,)
    ).fetchone()
    return None if row is None else _from_row(connection, "cover", row)


def with_summaries(connection: sqlite3.Connection, titles: list[Record]) -> list[Record]:
    found = summaries(connection, [title["id"] for title in titles])
    return [{**title, "summary": found[title["id"]]} for title in titles]


def filter_values(
    connection: sqlite3.Connection,
    category: str,
    scope: Literal["title", "copy"],
    path: str,
    limit: int = 200,
) -> list[Record]:
    """The values in use for one filter, with how many live titles have each."""
    if scope == "title":
        source = "titles t, json_each(t.details, ?) j WHERE"
    else:
        source = (
            "titles t JOIN copies c ON c.title_id = t.id AND c.deleted_at IS NULL,"
            " json_each(c.details, ?) j WHERE"
        )
    rows = connection.execute(
        "SELECT CAST(j.value AS TEXT) AS value, COUNT(DISTINCT t.id) AS count"  # noqa: S608
        f" FROM {source} t.deleted_at IS NULL AND t.category = ? AND j.value IS NOT NULL"
        " GROUP BY 1 ORDER BY 2 DESC, 1 LIMIT ?",
        (f"$.{path}", category, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def recent_titles(
    connection: sqlite3.Connection, category: str | None = None, limit: int = 8
) -> list[Record]:
    """Titles by their newest live copy, of one category or of all."""
    only = "" if category is None else " AND t.category = ?"
    values: list[Any] = [] if category is None else [category]
    rows = connection.execute(
        "SELECT t.* FROM titles t JOIN copies c ON c.title_id = t.id AND c.deleted_at IS NULL"  # noqa: S608
        f" WHERE t.deleted_at IS NULL{only} GROUP BY t.id"
        " ORDER BY MAX(c.created_at) DESC, MAX(c.rowid) DESC LIMIT ?",
        [*values, limit],
    ).fetchall()
    return [_from_row(connection, "title", row) for row in rows]


def category_used(connection: sqlite3.Connection, category: str) -> bool:
    """Whether a live title is of this category, known to this server or not."""
    row = connection.execute(
        "SELECT 1 FROM titles WHERE category = ? AND deleted_at IS NULL LIMIT 1", (category,)
    ).fetchone()
    return row is not None


def search_by_category(
    connection: sqlite3.Connection, terms: tuple[str, ...], limit: int = 5
) -> list[Record]:
    """Owned titles that match, a few of each category, with how many there are."""
    where, values = _where(TitleQuery(terms=terms, owned=True))
    rows = connection.execute(
        "WITH found AS (SELECT t.id, COUNT(*) OVER (PARTITION BY t.category) AS total,"  # noqa: S608
        f" ROW_NUMBER() OVER (PARTITION BY t.category ORDER BY {_CORE_SORTS['name']}, t.id)"
        f" AS place FROM titles t WHERE {where})"
        " SELECT t.*, found.total FROM found JOIN titles t ON t.id = found.id"
        " WHERE found.place <= ? ORDER BY t.category, found.place",
        [*values, limit],
    ).fetchall()
    groups: dict[str, Record] = {}
    for row in rows:
        group = groups.setdefault(
            row["category"], {"category": row["category"], "total": row["total"], "items": []}
        )
        group["items"].append(_from_row(connection, "title", row))
    for group in groups.values():
        group["items"] = with_summaries(connection, group["items"])
    return list(groups.values())


def counts_by_category(connection: sqlite3.Connection) -> list[Record]:
    """Owned titles in every category, including ones this server does not know."""
    rows = connection.execute(
        "SELECT t.category, COUNT(DISTINCT t.id) AS titles, SUM(c.quantity) AS quantity"
        " FROM titles t JOIN copies c ON c.title_id = t.id AND c.deleted_at IS NULL"
        " WHERE t.deleted_at IS NULL GROUP BY t.category ORDER BY t.category"
    ).fetchall()
    return [dict(row) for row in rows]


def wanted_count(connection: sqlite3.Connection) -> int:
    row = connection.execute("SELECT COUNT(*) FROM wishlist_entries WHERE deleted_at IS NULL")
    return int(row.fetchone()[0])


def live_entries(connection: sqlite3.Connection, title_id: str) -> list[Record]:
    """A title's wishlist entries, without the mark."""
    rows = connection.execute(
        "SELECT * FROM wishlist_entries WHERE title_id = ? AND deleted_at IS NULL"
        " ORDER BY priority, created_at, id",
        (title_id,),
    ).fetchall()
    return [_from_row(connection, "wishlist", row) for row in rows]


def entries_of(connection: sqlite3.Connection, user_id: str) -> list[Record]:
    """One person's list, highest priority first."""
    rows = connection.execute(
        "SELECT * FROM wishlist_entries WHERE user_id = ? AND deleted_at IS NULL"
        " ORDER BY priority, created_at, id",
        (user_id,),
    ).fetchall()
    return [_from_row(connection, "wishlist", row) for row in rows]


def on_list(connection: sqlite3.Connection, title_id: str, user_id: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM wishlist_entries WHERE title_id = ? AND user_id = ? AND deleted_at IS NULL",
        (title_id, user_id),
    ).fetchone()
    return row is not None


# The mark, "someone is on it", is never part of a record: it has no version, and it is not
# in the feed or the history. The list's owner must not learn of it.


def marker(connection: sqlite3.Connection, entry_id: str) -> str | None:
    row = connection.execute(
        "SELECT user_id FROM wishlist_marks WHERE entry_id = ?", (entry_id,)
    ).fetchone()
    return None if row is None else str(row[0])


def set_mark(connection: sqlite3.Connection, entry_id: str, user_id: str, at: str) -> None:
    connection.execute(
        "INSERT OR IGNORE INTO wishlist_marks (entry_id, user_id, created_at) VALUES (?, ?, ?)",
        (entry_id, user_id, at),
    )


def clear_mark(connection: sqlite3.Connection, entry_id: str) -> None:
    connection.execute("DELETE FROM wishlist_marks WHERE entry_id = ?", (entry_id,))


def as_seen_by(connection: sqlite3.Connection, entry: Record, viewer_id: str) -> Record:
    """An entry with ``marked_by``, except for the person whose list it is."""
    if entry["user_id"] == viewer_id:
        return entry
    return {**entry, "marked_by": marker(connection, entry["id"])}


def live_photos(connection: sqlite3.Connection, copy_id: str) -> list[Record]:
    rows = connection.execute(
        "SELECT * FROM photos WHERE copy_id = ? AND deleted_at IS NULL ORDER BY created_at, rowid",
        (copy_id,),
    ).fetchall()
    return [_from_row(connection, "photo", row) for row in rows]


def photo_count(connection: sqlite3.Connection, copy_id: str) -> int:
    row = connection.execute(
        "SELECT COUNT(*) FROM photos WHERE copy_id = ? AND deleted_at IS NULL", (copy_id,)
    ).fetchone()
    return int(row[0])


# A category and the copy detail that means a copy of it is nowhere.
Nowhere = Sequence[tuple[str, str]]


def _somewhere(nowhere: Nowhere) -> tuple[str, list[str]]:
    """Leaves out the copies that are nowhere and have no location."""
    clause = " AND NOT (c.location_id IS NULL AND t.category = ?"
    clause += " AND json_extract(c.details, ?) IS NOT NULL)"
    values = [value for category, detail in nowhere for value in (category, f"$.{detail}")]
    return clause * len(nowhere), values


def copies_in(
    connection: sqlite3.Connection,
    location_id: str | None,
    limit: int,
    offset: int,
    nowhere: Nowhere = (),
) -> tuple[list[Record], int]:
    """Live copies in one location, or in none, by title name."""
    without, bound = _somewhere(nowhere)
    source = (
        "FROM copies c JOIN titles t ON t.id = c.title_id"
        " WHERE c.deleted_at IS NULL AND t.deleted_at IS NULL AND c.location_id IS ?" + without
    )
    total = connection.execute(f"SELECT COUNT(*) {source}", (location_id, *bound)).fetchone()[0]  # noqa: S608
    rows = connection.execute(
        "SELECT c.*, t.name AS title_name, t.category AS title_category "  # noqa: S608
        f"{source} ORDER BY t.name COLLATE NOCASE, t.id, c.created_at, c.rowid LIMIT ? OFFSET ?",
        (location_id, *bound, limit, offset),
    ).fetchall()
    items = [
        {
            **_from_row(connection, "copy", row),
            "title": {
                "id": row["title_id"],
                "name": row["title_name"],
                "category": row["title_category"],
            },
        }
        for row in rows
    ]
    return items, total


def location_counts(connection: sqlite3.Connection, nowhere: Nowhere = ()) -> dict[str, int]:
    without, bound = _somewhere(nowhere)
    rows = connection.execute(
        "SELECT COALESCE(c.location_id, 'none') AS place, SUM(c.quantity) AS quantity"  # noqa: S608
        " FROM copies c JOIN titles t ON t.id = c.title_id"
        f" WHERE c.deleted_at IS NULL AND t.deleted_at IS NULL{without} GROUP BY 1",
        bound,
    ).fetchall()
    return {"none": 0, **{row["place"]: row["quantity"] for row in rows}}
