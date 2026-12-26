"""Wishlists: personal, visible to both, with a mark the list's owner never sees."""

import sqlite3
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from pydantic import Field

from bowershelf import store
from bowershelf.api.catalogue import (
    Body,
    Cents,
    Currency,
    Link,
    NewCopy,
    Notes,
    Priority,
    Save,
    WishFields,
    check_entry,
    create_copy_of,
    create_entry,
    deleted,
    live_title,
    remove_title,
    submitted,
    title_view,
)
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep, format_time
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser, SignedInUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")


class NewEntry(WishFields):
    title_id: UUID


class EntryChanges(Body):
    priority: Priority = 2
    target_price_cents: Cents | None = None
    currency: Currency | None = None
    link: Link | None = None
    notes: Notes | None = None


class GotIt(Body):
    version: int
    new_copy: NewCopy = Field(alias="copy")  # "copy" is taken by BaseModel


def _live_entry(connection: sqlite3.Connection, entry_id: UUID) -> Record:
    entry = store.get(connection, "wishlist", str(entry_id))
    if entry is None or entry["deleted_at"] is not None:
        raise api_error(404, "not_found", "There is no such entry")
    return entry


def _own_entry(connection: sqlite3.Connection, entry_id: UUID, user: SignedInUser) -> None:
    """Refuse everyone but the list's owner, before anything else is said about the entry."""
    entry = store.get(connection, "wishlist", str(entry_id))
    if entry is not None and entry["user_id"] != user.id:
        raise api_error(403, "not_your_list", "Only the person whose list this is can change it")


@router.get("/wishlist")
def list_entries(
    current: CurrentUser, database: DatabaseDep, user: UUID | None = None
) -> dict[str, Any]:
    with database.read() as connection:
        entries = store.entries_of(connection, current.id if user is None else str(user))
        covers = store.summaries(connection, [entry["title_id"] for entry in entries])
        items = []
        for entry in entries:
            title = live_title(connection, entry["title_id"])
            items.append(
                {
                    **store.as_seen_by(connection, entry, current.id),
                    "title": {
                        **{key: title[key] for key in ("id", "name", "category", "year")},
                        "details": title["details"],
                        "copies": store.live_copies(connection, title["id"]),
                        "cover": covers[title["id"]]["cover"],
                    },
                }
            )
    return {"items": items}


@router.post("/wishlist", status_code=201)
def add_entry(
    body: NewEntry,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    currency = request.app.state.settings.currency
    with database.write() as connection:
        live_title(connection, str(body.title_id))
        writer = Writer(connection, user, clock.now(), registry)
        return create_entry(writer, str(body.title_id), body, currency)


@router.patch("/wishlist/{entry_id}")
def save_entry(
    entry_id: UUID,
    body: Save,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    changes = submitted(EntryChanges, body.changes)
    currency = request.app.state.settings.currency
    with database.write() as connection:
        _own_entry(connection, entry_id, user)
        writer = Writer(connection, user, clock.now(), registry)
        before = writer.current("wishlist", entry_id, body.version, body.changes)
        after = {**before, **changes}
        # Clearing the price takes the old currency with it.
        if after["target_price_cents"] is None and "currency" not in changes:
            after["currency"] = None
        check_entry(after, currency)
        return writer.save("wishlist", before, after)


@router.delete("/wishlist/{entry_id}", status_code=204)
def delete_entry(
    entry_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        _own_entry(connection, entry_id, user)
        writer = Writer(connection, user, clock.now(), registry)
        entry = writer.current("wishlist", entry_id, version, {})
        deletion_id = uuid4().hex
        others = [
            other
            for other in store.live_entries(connection, entry["title_id"])
            if other["id"] != entry["id"]
        ]
        if others or store.live_copies(connection, entry["title_id"]):
            writer.remove("wishlist", entry, deletion_id)
        else:
            # Nothing else keeps the title: it goes too, in the same group.
            remove_title(writer, live_title(connection, entry["title_id"]), deletion_id)
    return deleted(deletion_id)


@router.post("/wishlist/{entry_id}/got-it")
def got_it(
    entry_id: UUID,
    body: GotIt,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    """The wanted thing is here: add the copy and take the entry off the list, together."""
    currency = request.app.state.settings.currency
    with database.write() as connection:
        _own_entry(connection, entry_id, user)
        writer = Writer(connection, user, clock.now(), registry)
        entry = writer.current("wishlist", entry_id, body.version, {})
        title = live_title(connection, entry["title_id"])
        category = registry.get(title["category"])
        if category is None:
            raise api_error(422, "unknown_category", "There is no such category")
        create_copy_of(writer, category, title["id"], body.new_copy, currency)
        writer.remove("wishlist", entry, uuid4().hex)
        return title_view(connection, title, user)


def _markable(connection: sqlite3.Connection, entry_id: UUID, user: SignedInUser) -> Record:
    entry = _live_entry(connection, entry_id)
    # The same answer whether or not there is a mark.
    if entry["user_id"] == user.id:
        raise api_error(403, "own_entry", "You cannot do that to your own list")
    if store.marker(connection, entry["id"]) not in (None, user.id):
        raise api_error(409, "already_marked", "Someone else is on it")
    return entry


@router.put("/wishlist/{entry_id}/mark", status_code=204)
def mark(entry_id: UUID, user: CurrentUser, database: DatabaseDep, clock: ClockDep) -> Response:
    with database.write() as connection:
        entry = _markable(connection, entry_id, user)
        store.set_mark(connection, entry["id"], user.id, format_time(clock.now()))
    return Response(status_code=204)


@router.delete("/wishlist/{entry_id}/mark", status_code=204)
def unmark(entry_id: UUID, user: CurrentUser, database: DatabaseDep) -> Response:
    with database.write() as connection:
        store.clear_mark(connection, _markable(connection, entry_id, user)["id"])
    return Response(status_code=204)
