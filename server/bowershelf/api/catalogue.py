"""Titles, copies and locations.

Every save names the version it was made against. The read, the comparison and the
write happen in one write transaction, so a stale save is always refused.
"""

import sqlite3
from datetime import date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from bowershelf import store
from bowershelf.barcodes import BarcodeError, normalise
from bowershelf.categories.contract import BarcodePolicy, Category, Details
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.clock import ClockDep, format_time
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.ids import canonical_id
from bowershelf.recorder import record
from bowershelf.security.sessions import CurrentUser, SignedInUser
from bowershelf.store import SHARED, Kind, Record

router = APIRouter(prefix="/api/v1")

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Year = Annotated[int, Field(ge=0, le=9999)]
Quantity = Annotated[int, Field(ge=1, le=1_000_000)]
Cents = Annotated[int, Field(ge=0, le=10**12)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Owner = Literal["shared"] | UUID


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewCopy(Body):
    id: UUID | None = None
    owner: Owner
    location_id: UUID | None = None
    quantity: Quantity = 1
    price_cents: Cents | None = None
    currency: Currency | None = None
    purchase_date: date | None = None
    bought_from: str | None = None
    notes: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class NewCopyOfTitle(NewCopy):
    title_id: UUID


class NewTitle(Body):
    id: UUID | None = None
    category: str
    name: Name
    year: Year | None = None
    barcodes: list[str] = Field(default_factory=list, max_length=100)
    details: dict[str, Any]
    copies: list[NewCopy] = Field(min_length=1, max_length=100)


class NewLocation(Body):
    id: UUID | None = None
    name: Name


class Save(Body):
    version: int
    changes: dict[str, Any]


# What may change. A key that is absent stays as it is; category and title_id are not here.
class TitleChanges(Body):
    name: Name = ""
    year: Year | None = None
    barcodes: list[str] = Field(default_factory=list, max_length=100)
    details: dict[str, Any] = Field(default_factory=dict)


class CopyChanges(Body):
    owner: Owner = "shared"
    location_id: UUID | None = None
    quantity: Quantity = 1
    price_cents: Cents | None = None
    currency: Currency | None = None
    purchase_date: date | None = None
    bought_from: str | None = None
    notes: str | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class LocationChanges(Body):
    name: Name = ""


def _problems(error: ValidationError) -> list[dict[str, Any]]:
    return [
        {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
        for item in error.errors()
    ]


def _submitted[Changes: Body](model: type[Changes], changes: dict[str, Any]) -> dict[str, Any]:
    """Check the shape of a save and return only the keys that were sent."""
    try:
        parsed = model.model_validate(changes)
    except ValidationError as error:
        raise api_error(
            422, "invalid_changes", "Those changes cannot be saved", errors=_problems(error)
        ) from None
    return {name: getattr(parsed, name) for name in parsed.model_fields_set}


def _category(registry: Registry, key: str) -> Category:
    category = registry.get(key)
    if category is None:
        raise api_error(422, "unknown_category", "There is no such category")
    return category


def _details(model: type[Details], details: dict[str, Any]) -> dict[str, Any]:
    try:
        parsed = model.model_validate(details)
    except ValidationError as error:
        raise api_error(
            422, "invalid_details", "The details are not valid", errors=_problems(error)
        ) from None
    return parsed.model_dump(mode="json", exclude_none=True)


def _merged_details(
    model: type[Details], current: dict[str, Any], changes: dict[str, Any]
) -> dict[str, Any]:
    """Merge by key: absent keys stay, null clears. Unknown keys are refused, never dropped."""
    unknown = sorted(set(changes) - set(model.model_fields))
    if unknown:
        raise api_error(
            422,
            "invalid_details",
            "The details are not valid",
            errors=[{"field": name, "message": "Unknown field"} for name in unknown],
        )
    merged = {**current, **changes}
    return _details(model, {key: value for key, value in merged.items() if value is not None})


def _barcodes(category: Category, codes: list[str]) -> list[str]:
    if codes and category.barcodes is BarcodePolicy.NONE:
        raise api_error(422, "barcodes_not_used", f"{category.label} do not use barcodes")
    try:
        return sorted({normalise(code) for code in codes})
    except BarcodeError as error:
        raise api_error(422, "bad_barcode", str(error)) from None


def _check_copy(
    connection: sqlite3.Connection, category: Category, copy: Record, currency: str
) -> None:
    """The rules that hold for a new copy and for a saved one."""
    if copy["quantity"] > 1 and not category.allows_stacks:
        raise api_error(422, "stacks_not_allowed", "Add each copy on its own in this category")
    if copy["price_cents"] is None:
        if copy["currency"] is not None:
            raise api_error(422, "currency_without_price", "A currency needs a price")
    elif copy["currency"] is None:
        copy["currency"] = currency
    if copy["owner"] != SHARED and not store.user_exists(connection, copy["owner"]):
        raise api_error(422, "unknown_owner", "The owner is not one of the people here")
    if copy["location_id"] is not None:
        location = store.get(connection, "location", copy["location_id"])
        if location is None or location["deleted_at"] is not None:
            raise api_error(422, "unknown_location", "There is no such location")


def _plain(name: str, value: Any) -> Any:
    """A parsed value in its stored and public form."""
    if isinstance(value, UUID):
        return str(value)
    if name == "purchase_date" and value is not None:
        return value.isoformat()
    return value


def _fresh(record_id: str, now: datetime) -> Record:
    stamp = format_time(now)
    return {
        "id": record_id,
        "version": 1,
        "created_at": stamp,
        "updated_at": stamp,
        "deleted_at": None,
    }


def _create(
    connection: sqlite3.Connection,
    kind: Kind,
    new: Record,
    user: SignedInUser,
    now: datetime,
) -> None:
    if store.get(connection, kind, new["id"]) is not None:
        raise api_error(409, "id_exists", "Something with this ID already exists")
    store.insert(connection, kind, new)
    record(
        connection,
        actor_id=user.id,
        at=now,
        entity_type=kind,
        entity_id=new["id"],
        version=new["version"],
        action="create",
        before=None,
        after=new,
    )


def _create_copy(
    connection: sqlite3.Connection,
    category: Category,
    title_id: str,
    body: NewCopy,
    currency: str,
    user: SignedInUser,
    now: datetime,
) -> Record:
    values = {
        name: _plain(name, value)
        for name, value in body
        if name not in ("id", "title_id", "details")
    }
    copy = {
        **_fresh(canonical_id(body.id), now),
        **values,
        "title_id": title_id,
        "details": _details(category.copy_details, body.details),
        "details_version": category.details_version,
    }
    _check_copy(connection, category, copy, currency)
    _create(connection, "copy", copy, user, now)
    return copy


def _current(
    connection: sqlite3.Connection,
    kind: Kind,
    record_id: UUID,
    version: int,
    yours: dict[str, Any],
) -> Record:
    """The record to change, refusing a stale version before anything else."""
    current = store.get(connection, kind, str(record_id))
    if current is None:
        raise api_error(404, "not_found", "There is no such record")
    if current["version"] != version:
        conflicts = []
        for name, value in yours.items():
            if name == "details" and isinstance(value, dict):
                pairs = [
                    (f"details.{key}", current["details"].get(key), item)
                    for key, item in value.items()
                ]
            else:
                pairs = [(name, current.get(name), value)]
            conflicts += [
                {"field": field, "current": theirs, "yours": mine}
                for field, theirs, mine in pairs
                if theirs != mine
            ]
        raise api_error(
            409,
            "stale_version",
            "Someone else changed this first",
            current=current,
            yours=yours,
            conflicts=conflicts,
        )
    if current["deleted_at"] is not None:
        raise api_error(404, "not_found", "There is no such record")
    return current


def _save(
    connection: sqlite3.Connection,
    kind: Kind,
    before: Record,
    after: Record,
    user: SignedInUser,
    now: datetime,
) -> Record:
    """Write a change. Nothing changed means no new version, feed item or history."""
    if after == before:
        return before
    after = {**after, "version": before["version"] + 1, "updated_at": format_time(now)}
    store.update(connection, kind, after)
    record(
        connection,
        actor_id=user.id,
        at=now,
        entity_type=kind,
        entity_id=after["id"],
        version=after["version"],
        action="update",
        before=before,
        after=after,
    )
    return after


def _remove(
    connection: sqlite3.Connection,
    kind: Kind,
    before: Record,
    user: SignedInUser,
    now: datetime,
) -> None:
    """Mark as deleted. The row stays."""
    stamp = format_time(now)
    version = before["version"] + 1
    store.update(
        connection,
        kind,
        {**before, "version": version, "updated_at": stamp, "deleted_at": stamp},
    )
    record(
        connection,
        actor_id=user.id,
        at=now,
        entity_type=kind,
        entity_id=before["id"],
        version=version,
        action="delete",
        before=before,
        after=None,
    )


def _live_title(connection: sqlite3.Connection, title_id: str) -> Record:
    title = store.get(connection, "title", title_id)
    if title is None or title["deleted_at"] is not None:
        raise api_error(404, "not_found", "There is no such title")
    return title


# Titles


@router.post("/titles", status_code=201)
def create_title(
    body: NewTitle,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    category = _category(registry, body.category)
    now = clock.now()
    title = {
        **_fresh(canonical_id(body.id), now),
        "category": category.key,
        "name": body.name,
        "year": body.year,
        "barcodes": _barcodes(category, body.barcodes),
        "details": _details(category.title_details, body.details),
        "details_version": category.details_version,
    }
    currency = request.app.state.settings.currency
    with database.write() as connection:
        _create(connection, "title", title, user, now)
        copies = [
            _create_copy(connection, category, title["id"], copy, currency, user, now)
            for copy in body.copies
        ]
    return {**title, "copies": copies}


@router.get("/titles")
def list_titles(
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    category: str | None = None,
    barcode: str | None = None,
    owner: Owner | None = None,
    location_id: UUID | None = None,
    filters: Annotated[list[str] | None, Query(alias="filter")] = None,
    sort: str = "name",
    order: Literal["asc", "desc"] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=10**12)] = 0,
) -> dict[str, Any]:
    chosen = None if category is None else _category(registry, category)
    if barcode is not None:
        try:
            barcode = normalise(barcode)
        except BarcodeError as error:
            raise api_error(422, "bad_barcode", str(error)) from None

    known = {spec.key: spec for spec in chosen.filters} if chosen else {}
    detail_filters = []
    for text in filters or []:
        key, colon, value = text.partition(":")
        if not colon:
            raise api_error(422, "bad_filter", "A filter is written key:value")
        if chosen is None:
            raise api_error(422, "category_required", "That filter needs a category")
        if key not in known:
            raise api_error(422, "unknown_filter", "There is no such filter")
        detail_filters.append(store.DetailFilter(known[key].scope, known[key].path, value))

    sort_path = None
    if sort not in ("name", "created_at", "year", "price"):
        sorts = {spec.key: spec.path for spec in chosen.sorts} if chosen else {}
        if sort not in sorts:
            raise api_error(422, "unknown_sort", "There is no such sort")
        sort_path = sorts[sort]

    query = store.TitleQuery(
        category=category,
        barcode=barcode,
        owner=None if owner is None else str(owner),
        location_id=None if location_id is None else str(location_id),
        filters=tuple(detail_filters),
        sort=sort,
        sort_path=sort_path,
        descending=order == "desc",
        limit=limit,
        offset=offset,
    )
    with database.read() as connection:
        items, total = store.find_titles(connection, query)
    return {"items": items, "total": total}


@router.get("/titles/{title_id}")
def get_title(title_id: UUID, user: CurrentUser, database: DatabaseDep) -> Record:
    with database.read() as connection:
        title = _live_title(connection, str(title_id))
        return {**title, "copies": store.live_copies(connection, title["id"])}


@router.patch("/titles/{title_id}")
def save_title(
    title_id: UUID,
    body: Save,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    changes = _submitted(TitleChanges, body.changes)
    with database.write() as connection:
        before = _current(connection, "title", title_id, body.version, body.changes)
        category = _category(registry, before["category"])
        after = {**before}
        for name, value in changes.items():
            if name == "barcodes":
                after[name] = _barcodes(category, value)
            elif name == "details":
                after[name] = _merged_details(category.title_details, before[name], value)
                if after[name] != before[name]:
                    after["details_version"] = category.details_version
            else:
                after[name] = value
        return _save(connection, "title", before, after, user, clock.now())


@router.delete("/titles/{title_id}", status_code=204)
def delete_title(
    title_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
) -> Response:
    now = clock.now()
    with database.write() as connection:
        title = _current(connection, "title", title_id, version, {})
        for copy in store.live_copies(connection, title["id"]):
            _remove(connection, "copy", copy, user, now)
        _remove(connection, "title", title, user, now)
    return Response(status_code=204)


# Copies


@router.post("/copies", status_code=201)
def create_copy(
    body: NewCopyOfTitle,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    currency = request.app.state.settings.currency
    with database.write() as connection:
        title = _live_title(connection, str(body.title_id))
        category = _category(registry, title["category"])
        return _create_copy(connection, category, title["id"], body, currency, user, clock.now())


@router.patch("/copies/{copy_id}")
def save_copy(
    copy_id: UUID,
    body: Save,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    changes = _submitted(CopyChanges, body.changes)
    currency = request.app.state.settings.currency
    with database.write() as connection:
        before = _current(connection, "copy", copy_id, body.version, body.changes)
        category = _category(registry, _live_title(connection, before["title_id"])["category"])
        after = {**before}
        for name, value in changes.items():
            if name == "details":
                after[name] = _merged_details(category.copy_details, before[name], value)
                if after[name] != before[name]:
                    after["details_version"] = category.details_version
            else:
                after[name] = _plain(name, value)
        # Clearing the price takes the old currency with it.
        if after["price_cents"] is None and "currency" not in changes:
            after["currency"] = None
        _check_copy(connection, category, after, currency)
        return _save(connection, "copy", before, after, user, clock.now())


@router.delete("/copies/{copy_id}", status_code=204)
def delete_copy(
    copy_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
) -> Response:
    with database.write() as connection:
        copy = _current(connection, "copy", copy_id, version, {})
        if len(store.live_copies(connection, copy["title_id"])) == 1:
            raise api_error(409, "last_copy", "Delete the title to remove its last copy")
        _remove(connection, "copy", copy, user, clock.now())
    return Response(status_code=204)


# Locations


def _check_location_name(connection: sqlite3.Connection, location: Record) -> None:
    if store.location_named(connection, location["name"], besides=location["id"]):
        raise api_error(409, "name_taken", "A location already has that name")


@router.get("/locations")
def list_locations(user: CurrentUser, database: DatabaseDep) -> list[Record]:
    with database.read() as connection:
        return store.list_locations(connection)


@router.post("/locations", status_code=201)
def create_location(
    body: NewLocation, user: CurrentUser, database: DatabaseDep, clock: ClockDep
) -> Record:
    now = clock.now()
    location = {**_fresh(canonical_id(body.id), now), "name": body.name}
    with database.write() as connection:
        _check_location_name(connection, location)
        _create(connection, "location", location, user, now)
    return location


@router.patch("/locations/{location_id}")
def save_location(
    location_id: UUID, body: Save, user: CurrentUser, database: DatabaseDep, clock: ClockDep
) -> Record:
    changes = _submitted(LocationChanges, body.changes)
    with database.write() as connection:
        before = _current(connection, "location", location_id, body.version, body.changes)
        after = {**before, **changes}
        _check_location_name(connection, after)
        return _save(connection, "location", before, after, user, clock.now())


@router.delete("/locations/{location_id}", status_code=204)
def delete_location(
    location_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
) -> Response:
    with database.write() as connection:
        location = _current(connection, "location", location_id, version, {})
        if store.location_in_use(connection, location["id"]):
            raise api_error(409, "location_in_use", "Move the copies out of this location first")
        _remove(connection, "location", location, user, clock.now())
    return Response(status_code=204)


# History


@router.get("/history/{entity_type}/{entity_id}")
def history(
    entity_type: Literal["user", "location", "title", "copy"],
    entity_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
) -> list[Record]:
    with database.read() as connection:
        entries = store.history(connection, entity_type, str(entity_id))
    if not entries:
        raise api_error(404, "not_found", "There is no history for that record")
    return entries
