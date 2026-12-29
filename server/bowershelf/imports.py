"""Comparing an imported file with what was imported before, and writing what was chosen.

An import only ever adds copies and, when asked, changes a count. It never deletes.
Each imported row is remembered by owner, so the same file again adds nothing.
"""

import csv
import hashlib
import json
import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from io import StringIO
from typing import Any

from bowershelf import store
from bowershelf.categories.contract import Category, Importer, ImportRow
from bowershelf.lookups.contract import Found
from bowershelf.store import Record


@dataclass(frozen=True)
class Earlier:
    """A row imported before, and the copy it became, if that is still there."""

    id: int
    row_key: str
    like_key: str
    name: str
    detail: str
    quantity: int
    copy: Record | None


@dataclass(frozen=True)
class Planned:
    row: ImportRow
    result: str  # new, same, changed, removed or unmatched
    found: Found | None = None
    earlier: Earlier | None = None
    reason: str = ""
    similar: bool = False


@dataclass(frozen=True)
class Plan:
    rows: list[Planned]
    missing: list[Earlier]
    titles: dict[str, str]  # identity -> the oldest live title that has it
    owned: dict[str, int]  # title id -> how many are owned
    # ``like_key`` of earlier rows that are not here, and whose absence says nothing.
    unsaid: tuple[str, ...] = ()

    def title_of(self, spec: Importer, found: Found) -> str | None:
        return next(
            (self.titles[key] for key in spec.identities(found.details) if key in self.titles),
            None,
        )


def _earlier(
    connection: sqlite3.Connection, category: str, importer: str, owner: str
) -> list[Earlier]:
    rows = connection.execute(
        "SELECT id, row_key, like_key, name, detail, quantity, copy_id FROM import_rows"
        " WHERE category = ? AND importer = ? AND owner = ? ORDER BY id",
        (category, importer, owner),
    ).fetchall()
    found = []
    for row in rows:
        copy = store.get(connection, "copy", row["copy_id"])
        if copy is not None and copy["deleted_at"] is not None:
            copy = None
        values = {name: row[name] for name in ("id", "row_key", "like_key", "name", "detail")}
        found.append(Earlier(**values, quantity=row["quantity"], copy=copy))
    return found


def _paired(rows: list[ImportRow], earlier: list[Earlier]) -> dict[int, Earlier]:
    """Which earlier row each row of the file is, by line.

    Rows that look the same are paired by equal quantity first, then in order.
    """
    groups: dict[str, list[Earlier]] = {}
    # Rows whose copy is still here are taken before those whose copy was deleted.
    for item in sorted(earlier, key=lambda item: (item.copy is None, item.id)):
        groups.setdefault(item.row_key, []).append(item)
    paired: dict[int, Earlier] = {}

    def pair(row: ImportRow, matches: bool) -> None:
        group = groups.get(row.row_key, [])
        for index, item in enumerate(group):
            quantities = {item.quantity, None if item.copy is None else item.copy["quantity"]}
            if not matches or row.quantity in quantities:
                paired[row.line] = group.pop(index)
                return

    usable = [row for row in rows if not row.problem]
    for row in usable:
        pair(row, matches=True)
    for row in usable:
        if row.line not in paired:
            pair(row, matches=False)
    return paired


def _titles(
    connection: sqlite3.Connection, category: str, spec: Importer
) -> tuple[dict[str, str], dict[str, int]]:
    titles: dict[str, str] = {}
    for row in connection.execute(
        "SELECT id, details FROM titles WHERE category = ? AND deleted_at IS NULL"
        " ORDER BY created_at, rowid",
        (category,),
    ):
        for key in spec.identities(json.loads(row["details"])):
            titles.setdefault(key, row["id"])
    owned = {
        row[0]: row[1]
        for row in connection.execute(
            "SELECT c.title_id, SUM(c.quantity) FROM copies c JOIN titles t ON t.id = c.title_id"
            " WHERE t.category = ? AND c.deleted_at IS NULL GROUP BY c.title_id",
            (category,),
        )
    }
    return titles, owned


def plan(
    connection: sqlite3.Connection,
    category: Category,
    spec: Importer,
    owner: str,
    rows: list[ImportRow],
    matches: Mapping[int, Found | str],
    doubtful: tuple[str, ...] = (),
) -> Plan:
    earlier = _earlier(connection, category.key, spec.key, owner)
    paired = _paired(rows, earlier)
    taken = {item.id for item in paired.values()}
    missing = [item for item in earlier if item.id not in taken and item.copy is not None]
    unsaid = tuple(item.like_key for item in missing if item.like_key.startswith(doubtful))
    missing = [item for item in missing if not item.like_key.startswith(doubtful)]
    alike = {item.like_key for item in missing}

    planned = []
    for row in rows:
        found = matches.get(row.line)
        before = paired.get(row.line)
        if not isinstance(found, Found):
            planned.append(Planned(row, "unmatched", reason=row.problem or found or ""))
        elif before is None:
            planned.append(Planned(row, "new", found, similar=row.like_key in alike))
        elif before.copy is None:
            planned.append(Planned(row, "removed", found, before))
        elif row.quantity in (before.quantity, before.copy["quantity"]):
            planned.append(Planned(row, "same", found, before))
        else:
            planned.append(Planned(row, "changed", found, before))
    titles, owned = _titles(connection, category.key, spec)
    return Plan(planned, missing, titles, owned, unsaid)


def digest(text: str, owner: str, currency: str, found: Plan) -> str:
    """Changes when the file, the choices or anything the preview relied on changes."""

    def version(item: Earlier | None) -> list[Any] | None:
        if item is None:
            return None
        copy = item.copy
        return [item.id, None if copy is None else [copy["id"], copy["version"]]]

    content = [
        text,
        owner,
        currency,
        [
            [item.row.line, item.result, item.reason, item.similar, version(item.earlier)]
            for item in found.rows
        ],
        [version(item) for item in found.missing],
    ]
    return hashlib.sha256(json.dumps(content).encode()).hexdigest()


def unmatched_csv(found: Plan) -> str:
    """The rows that could not be used, in the file's own columns, with the reason."""
    unmatched = [item for item in found.rows if item.result == "unmatched"]
    if not unmatched:
        return ""
    columns = [name for name in unmatched[0].row.cells if name != "Reason"]
    out = StringIO()
    writer = csv.DictWriter(out, [*columns, "Reason"], extrasaction="ignore")
    writer.writeheader()
    for item in unmatched:
        writer.writerow({**item.row.cells, "Reason": item.reason})
    return out.getvalue()


def shown(spec: Importer, found: Plan) -> dict[str, Any]:
    """The preview as it is sent."""
    lists: dict[str, list[Record]] = {"new": [], "changed": [], "removed": [], "unmatched": []}
    titles = set()
    for item in found.rows:
        row = item.row
        base = {"line": row.line, "name": row.name, "detail": row.detail}
        if item.found is not None:
            titles.add(item.found.ref)
        if item.result == "new" and item.found is not None:
            title_id = found.title_of(spec, item.found)
            lists["new"].append(
                {
                    **base,
                    "quantity": row.quantity,
                    "price_cents": row.price_cents,
                    "have": found.owned.get(title_id, 0) if title_id else 0,
                    "similar": item.similar,
                }
            )
        elif item.result == "changed" and item.earlier and item.earlier.copy:
            lists["changed"].append(
                {**base, "from": item.earlier.copy["quantity"], "to": row.quantity}
            )
        elif item.result == "removed":
            lists["removed"].append({**base, "quantity": row.quantity})
        elif item.result == "unmatched":
            name = row.name or row.cells.get("Name", "")
            lists["unmatched"].append({**base, "name": name, "reason": item.reason})
    missing = [
        {"name": item.name, "detail": item.detail, "quantity": item.copy["quantity"]}
        for item in found.missing
        if item.copy is not None
    ]
    cards = sum(item.row.quantity for item in found.rows)
    same = sum(item.result == "same" for item in found.rows)
    counts = {
        "rows": len(found.rows),
        "cards": cards,
        "titles": len(titles),
        "same": same,
        "missing": len(missing),
        **{name: len(items) for name, items in lists.items()},
    }
    return {"counts": counts, **lists, "missing": missing, "unmatched_csv": unmatched_csv(found)}
