"""Bringing in a file from elsewhere: look first, then confirm what to add.

The preview keeps nothing. Confirming sends the file again with the preview's digest, so
that nothing is written that was not shown.
"""

import hashlib
import sqlite3
from dataclasses import dataclass
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, StringConstraints

from bowershelf import imports, store
from bowershelf.api.catalogue import (
    Body,
    CategoryKey,
    Currency,
    NewCopy,
    Owner,
    add_title,
    create_copy_of,
)
from bowershelf.api.lookups import AccessDep, answering
from bowershelf.categories.contract import Category, Importer, ImportRow, ImportSpec
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.clock import ClockDep, format_time
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.lookups.contract import Access, Found
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import SHARED, Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")

_Key = Annotated[str, StringConstraints(max_length=64)]
_Lines = Annotated[list[int], Field(max_length=10_000)]


class Preview(Body):
    category: CategoryKey
    importer: _Key
    text: str  # the request limit of 1 MiB bounds it
    owner: Owner
    currency: Currency | None = None


class Confirm(Preview):
    location_id: UUID | None = None
    digest: Annotated[str, StringConstraints(max_length=64)]
    add: _Lines = Field(default_factory=list)
    change: _Lines = Field(default_factory=list)


@dataclass(frozen=True)
class _File:
    category: Category
    spec: ImportSpec
    owner: str
    currency: str
    rows: list[ImportRow]
    matches: dict[int, Found | str]


def _read(body: Preview, registry: Registry, access: Access, default_currency: str) -> _File:
    """The file, understood and looked up. No transaction is open meanwhile."""
    category = registry.get(body.category)
    if category is None:
        raise api_error(422, "unknown_category", "There is no such category")
    spec = next((item for item in category.imports if item.key == body.importer), None)
    if spec is None:
        raise api_error(422, "unknown_import", "There is no such import")
    with answering():
        rows = spec.read(body.text)
        matches = spec.match(access, rows)
    return _File(category, spec, str(body.owner), body.currency or default_currency, rows, matches)


def _file_digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def check_owner(connection: Any, owner: str) -> None:
    if owner != SHARED and not store.user_exists(connection, owner):
        raise api_error(422, "unknown_owner", "The owner is not one of the people here")


@router.post("/imports/preview")
def preview(
    body: Preview,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    access: AccessDep,
) -> Record:
    with database.read() as connection:
        check_owner(connection, str(body.owner))
    file = _read(body, registry, access, request.app.state.settings.currency)
    with database.read() as connection:
        found = imports.plan(
            connection, file.category, file.spec, file.owner, file.rows, file.matches
        )
        earlier = connection.execute(
            "SELECT owner, at FROM import_batches WHERE file_digest = ? AND category = ?"
            " AND importer = ? AND owner <> ? ORDER BY at",
            (_file_digest(body.text), file.category.key, file.spec.key, file.owner),
        ).fetchall()
    return {
        "digest": imports.digest(body.text, file.owner, file.currency, found),
        "currency": file.currency,
        **imports.shown(file.spec, found),
        "earlier": [dict(row) for row in earlier],
    }


@router.post("/imports", status_code=201)
def confirm(
    body: Confirm,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
    access: AccessDep,
) -> Record:
    with database.read() as connection:
        check_owner(connection, str(body.owner))
    file = _read(body, registry, access, request.app.state.settings.currency)
    add, change = set(body.add), set(body.change)
    location_id = None if body.location_id is None else str(body.location_id)
    with database.write() as connection:
        found = imports.plan(
            connection, file.category, file.spec, file.owner, file.rows, file.matches
        )
        if imports.digest(body.text, file.owner, file.currency, found) != body.digest:
            raise preview_changed()
        check_selection(found, add, change)
        check_location(connection, location_id)
        writer = Writer(connection, user, clock.now(), registry)
        return write_chosen(
            writer,
            file.category,
            file.spec,
            file.owner,
            file.currency,
            _file_digest(body.text),
            found,
            add,
            change,
            location_id,
        )


def preview_changed() -> HTTPException:
    return api_error(409, "preview_changed", "Something changed since the preview. Look again")


def check_selection(found: imports.Plan, add: set[int], change: set[int]) -> None:
    may_add = {i.row.line for i in found.rows if i.result in ("new", "removed")}
    may_change = {i.row.line for i in found.rows if i.result == "changed"}
    if not add <= may_add or not change <= may_change:
        raise api_error(422, "bad_selection", "Those rows cannot be imported that way")


def check_location(connection: sqlite3.Connection, location_id: str | None) -> None:
    if location_id is not None:
        location = store.get(connection, "location", location_id)
        if location is None or location["deleted_at"] is not None:
            raise api_error(422, "unknown_location", "There is no such location")


def write_chosen(
    writer: Writer,
    category: Category,
    spec: Importer,
    owner: str,
    currency: str,
    file_digest: str,
    found: imports.Plan,
    add: set[int],
    change: set[int],
    location_id: str | None,
) -> Record:
    """Write what was chosen, in the caller's transaction."""
    connection = writer.connection
    batch_id = str(uuid4())
    connection.execute(
        "INSERT INTO import_batches (id, at, user_id, category, importer, owner,"
        " file_digest, rows, added, changed, unmatched)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            batch_id,
            format_time(writer.now),
            writer.user.id,
            category.key,
            spec.key,
            owner,
            file_digest,
            len(found.rows),
            len(add),
            len(change),
            sum(i.result == "unmatched" for i in found.rows),
        ),
    )
    titles_added = 0
    for item in found.rows:
        row = item.row
        if row.line in change and item.earlier and item.earlier.copy:
            copy = item.earlier.copy
            writer.save("copy", copy, {**copy, "quantity": row.quantity})
            connection.execute(
                "UPDATE import_rows SET batch_id = ?, quantity = ? WHERE id = ?",
                (batch_id, row.quantity, item.earlier.id),
            )
        if row.line not in add or item.found is None:
            continue
        title_id = found.title_of(spec, item.found)
        if title_id is None:
            title_id = str(uuid4())
            add_title(
                writer,
                category,
                title_id,
                item.found.name,
                item.found.year,
                item.found.barcodes,
                {**row.title_details, **item.found.details},
            )
            titles_added += 1
            for key in spec.identities(item.found.details):
                found.titles.setdefault(key, title_id)
        new = NewCopy.model_validate(
            {
                "owner": owner,
                "location_id": location_id,
                "quantity": row.quantity,
                "price_cents": row.price_cents,
                "currency": None if row.price_cents is None else currency,
                "notes": row.notes,
                "details": row.copy_details,
            }
        )
        made = create_copy_of(writer, category, title_id, new, currency)
        values = (batch_id, row.row_key, row.like_key, row.name, row.detail, row.quantity)
        if item.earlier is None:
            connection.execute(
                "INSERT INTO import_rows (batch_id, row_key, like_key, name, detail,"
                " quantity, copy_id, category, importer, owner)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (*values, made["id"], category.key, spec.key, owner),
            )
        else:  # deleted here and asked for again: the row now stands for the new copy
            connection.execute(
                "UPDATE import_rows SET batch_id = ?, row_key = ?, like_key = ?, name = ?,"
                " detail = ?, quantity = ?, copy_id = ? WHERE id = ?",
                (*values, made["id"], item.earlier.id),
            )
    return {
        "batch_id": batch_id,
        "titles_added": titles_added,
        "added": len(add),
        "changed": len(change),
    }
