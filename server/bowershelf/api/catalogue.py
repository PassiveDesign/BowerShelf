"""Titles, copies and locations, and the wishlist rules that titles share.

Every save names the version it was made against. The read, the comparison and the
write happen in one write transaction, so a stale save is always refused.
"""

import re
import sqlite3
from datetime import date
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from bowershelf import covers, search, store
from bowershelf.barcodes import BarcodeError, normalise
from bowershelf.categories.contract import BarcodePolicy, Category, Details
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.ids import canonical_id
from bowershelf.security.sessions import CurrentUser, SignedInUser
from bowershelf.store import SHARED, Record
from bowershelf.writer import Writer, fresh

router = APIRouter(prefix="/api/v1")

DELETION_HEADER = "X-BowerShelf-Deletion-Id"

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
Year = Annotated[int, Field(ge=0, le=9999)]
Quantity = Annotated[int, Field(ge=1, le=1_000_000)]
Cents = Annotated[int, Field(ge=0, le=10**12)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Owner = Literal["shared"] | UUID
BoughtFrom = Annotated[str, StringConstraints(max_length=500)]
Notes = Annotated[str, StringConstraints(max_length=10_000)]
CategoryKey = Annotated[str, StringConstraints(max_length=64)]
# Checked for length before the digits are looked at.
Barcode = Annotated[str, StringConstraints(max_length=64)]
FilterText = Annotated[str, StringConstraints(max_length=600)]
Priority = Literal[1, 2, 3]  # 1 is highest
# Checked by hand, so that a bad or long link gets one plain answer. It is never fetched.
Link = str
MAX_LINK = 2000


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
    bought_from: BoughtFrom | None = None
    notes: Notes | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class NewCopyOfTitle(NewCopy):
    title_id: UUID


class WishFields(Body):
    id: UUID | None = None
    priority: Priority = 2
    target_price_cents: Cents | None = None
    currency: Currency | None = None
    link: Link | None = None
    notes: Notes | None = None


class NewTitle(Body):
    id: UUID | None = None
    category: CategoryKey
    name: Name
    year: Year | None = None
    barcodes: list[Barcode] = Field(default_factory=list, max_length=100)
    details: dict[str, Any]
    copies: list[NewCopy] = Field(default_factory=list, max_length=100)
    wishlist: WishFields | None = None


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
    barcodes: list[Barcode] = Field(default_factory=list, max_length=100)
    details: dict[str, Any] = Field(default_factory=dict)
    cover_photo_id: UUID | None = None


class CopyChanges(Body):
    owner: Owner = "shared"
    location_id: UUID | None = None
    quantity: Quantity = 1
    price_cents: Cents | None = None
    currency: Currency | None = None
    purchase_date: date | None = None
    bought_from: BoughtFrom | None = None
    notes: Notes | None = None
    details: dict[str, Any] = Field(default_factory=dict)


class Moving(Body):
    id: UUID
    version: int


class Move(Body):
    copies: list[Moving] = Field(min_length=1, max_length=500)
    location_id: UUID | None


class LocationChanges(Body):
    name: Name = ""


def _problems(error: ValidationError) -> list[dict[str, Any]]:
    return [
        {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
        for item in error.errors()
    ]


def submitted[Changes: Body](model: type[Changes], changes: dict[str, Any]) -> dict[str, Any]:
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
        raise api_error(422, "unknown_category", "There is no such type")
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
        raise api_error(422, "barcodes_not_used", f"{category.label}: barcodes are not used here")
    try:
        return sorted({normalise(code) for code in codes})
    except BarcodeError as error:
        raise api_error(422, "bad_barcode", str(error)) from None


def _check_copy(
    connection: sqlite3.Connection, category: Category, copy: Record, currency: str
) -> None:
    """The rules that hold for a new copy and for a saved one."""
    if copy["quantity"] > 1 and not category.allows_stacks:
        raise api_error(422, "stacks_not_allowed", "Add each copy on its own for this type")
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


def check_entry(entry: Record, currency: str) -> None:
    """The rules that hold for a new wishlist entry and for a saved one."""
    if entry["target_price_cents"] is None:
        if entry["currency"] is not None:
            raise api_error(422, "currency_without_price", "A currency needs a price")
    elif entry["currency"] is None:
        entry["currency"] = currency
    link = entry["link"]
    if link is None:
        return
    try:
        parts = urlsplit(link)
        usable = (
            len(link) <= MAX_LINK and parts.scheme in ("http", "https") and bool(parts.hostname)
        )
    except ValueError:
        usable = False
    if not usable:
        raise api_error(422, "bad_link", "A link starts with http:// or https://")


def create_entry(writer: Writer, title_id: str, body: WishFields, currency: str) -> Record:
    """Put a title on the signed-in person's own list."""
    entry = {
        **writer.fresh(canonical_id(body.id)),
        "title_id": title_id,
        "user_id": writer.user.id,
        "priority": body.priority,
        "target_price_cents": body.target_price_cents,
        "currency": body.currency,
        "link": body.link,
        "notes": body.notes,
    }
    check_entry(entry, currency)
    if store.on_list(writer.connection, title_id, writer.user.id):
        raise api_error(409, "already_on_list", "That is already on your list")
    writer.create("wishlist", entry)
    return entry


def title_view(connection: sqlite3.Connection, title: Record, user: SignedInUser) -> Record:
    """A title with everything that hangs off it, as this person may see it."""
    copies = store.live_copies(connection, title["id"])
    return {
        **title,
        "cover": store.summaries(connection, [title["id"]])[title["id"]]["cover"],
        "copies": copies,
        "photos": [photo for copy in copies for photo in store.live_photos(connection, copy["id"])],
        "wishlist": [
            store.as_seen_by(connection, entry, user.id)
            for entry in store.live_entries(connection, title["id"])
        ],
        "plays": store.live_plays(connection, title["id"]),
        # Those taken back too: a save names the version it was made against.
        "ratings": store.ratings_of(connection, title["id"]),
        "statuses": store.statuses_of(connection, title["id"]),
        "playtimes": store.playtimes_of(connection, title["id"]),
    }


def _plain(name: str, value: Any) -> Any:
    """A parsed value in its stored and public form."""
    if isinstance(value, UUID):
        return str(value)
    if name == "purchase_date" and value is not None:
        return value.isoformat()
    return value


def create_copy_of(
    writer: Writer,
    category: Category,
    title_id: str,
    body: NewCopy,
    currency: str,
) -> Record:
    values = {
        name: _plain(name, value)
        for name, value in body
        if name not in ("id", "title_id", "details")
    }
    copy = {
        **writer.fresh(canonical_id(body.id)),
        **values,
        "title_id": title_id,
        "details": _details(category.copy_details, body.details),
        "details_version": category.details_version,
    }
    _check_copy(writer.connection, category, copy, currency)
    writer.create("copy", copy)
    return copy


def deleted(deletion_id: str) -> Response:
    return Response(status_code=204, headers={DELETION_HEADER: deletion_id})


def remove_copy(writer: Writer, copy: Record, deletion_id: str) -> None:
    """Delete a copy and its photos, as one group."""
    for photo in store.live_photos(writer.connection, copy["id"]):
        writer.remove("photo", photo, deletion_id)
    writer.remove("copy", copy, deletion_id)


def remove_title(writer: Writer, title: Record, deletion_id: str) -> None:
    """Delete a title and everything that hangs off it, as one group."""
    for copy in store.live_copies(writer.connection, title["id"]):
        remove_copy(writer, copy, deletion_id)
    for entry in store.live_entries(writer.connection, title["id"]):
        writer.remove("wishlist", entry, deletion_id)
    for play in store.live_plays(writer.connection, title["id"]):
        writer.remove("play", play, deletion_id)
    for rating in store.ratings_of(writer.connection, title["id"]):
        writer.remove("rating", rating, deletion_id)
    for status in store.statuses_of(writer.connection, title["id"]):
        writer.remove("status", status, deletion_id)
    for playtime in store.playtimes_of(writer.connection, title["id"]):
        writer.remove("playtime", playtime, deletion_id)
    cover = store.live_cover(writer.connection, title["id"])
    if cover is not None:
        writer.remove("cover", cover, deletion_id)
    covers.forget(writer.connection, title["id"])
    writer.remove("title", title, deletion_id)


def live_title(connection: sqlite3.Connection, title_id: str) -> Record:
    title = store.get(connection, "title", title_id)
    if title is None or title["deleted_at"] is not None:
        raise api_error(404, "not_found", "There is no such title")
    return title


# Titles


def add_title(
    writer: Writer,
    category: Category,
    title_id: str,
    name: str,
    year: int | None,
    barcodes: list[str],
    details: dict[str, Any],
) -> Record:
    """Write a new title, and ask for its cover. The caller adds what keeps it."""
    title = {
        **writer.fresh(title_id),
        "category": category.key,
        "name": name,
        "year": year,
        "barcodes": _barcodes(category, barcodes),
        "details": _details(category.title_details, details),
        "details_version": category.details_version,
        "cover_photo_id": None,
    }
    writer.create("title", title)
    covers.request(writer, category, None, title)
    return title


def write_title(writer: Writer, registry: Registry, body: NewTitle, currency: str) -> Record:
    """A new title with its copies and, if asked for, a place on the person's list."""
    category = _category(registry, body.category)
    if not body.copies and body.wishlist is None:
        raise api_error(422, "copy_or_wishlist_required", "Add a copy, or put it on your list")
    title = add_title(
        writer,
        category,
        canonical_id(body.id),
        body.name,
        body.year,
        body.barcodes,
        body.details,
    )
    for copy in body.copies:
        create_copy_of(writer, category, title["id"], copy, currency)
    if body.wishlist is not None:
        create_entry(writer, title["id"], body.wishlist, currency)
    return title


@router.post("/titles", status_code=201)
def create_title(
    body: NewTitle,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    currency = request.app.state.settings.currency
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        title = write_title(writer, registry, body, currency)
        return title_view(connection, title, user)


_NUMBER = re.compile(r"[1-9][0-9]{0,5}")


def read_filters(chosen: Category | None, texts: list[str]) -> tuple[store.DetailFilter, ...]:
    """A category's filters as they are written in a request, ``key:value``."""
    known = {spec.key: spec for spec in chosen.filters} if chosen else {}
    found = []
    for text in texts:
        key, colon, value = text.partition(":")
        if not colon:
            raise api_error(422, "bad_filter", "A filter is written key:value")
        if chosen is None:
            raise api_error(422, "category_required", "That filter needs a type")
        if key not in known:
            raise api_error(422, "unknown_filter", "There is no such filter")
        spec = known[key]
        if spec.match != "equals" and not _NUMBER.fullmatch(value):
            raise api_error(422, "bad_filter", "That filter needs a whole number")
        found.append(store.DetailFilter(spec.scope, spec.path, value, spec.match, spec.upper))
    return tuple(found)


HalfStars = Annotated[int, Query(ge=1, le=10)]


def read_status(chosen: Category | None, category: str | None, status: str | None) -> str | None:
    """A ``play_status`` as it is written in a request: a status of the type, or ``none``."""
    if status is None:
        return None
    if category is None:
        raise api_error(422, "category_required", "That filter needs a type")
    words = {spec.key for spec in chosen.statuses} if chosen else set()
    if not words or (status != "none" and status not in words):
        raise api_error(422, "unknown_status", "There is no such status")
    return status


@router.get("/titles")
def list_titles(
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    category: str | None = None,
    barcode: str | None = None,
    owner: Owner | None = None,
    location_id: UUID | None = None,
    filters: Annotated[list[FilterText] | None, Query(alias="filter", max_length=20)] = None,
    sort: str = "name",
    order: Literal["asc", "desc"] = "asc",
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=10**12)] = 0,
    q: Annotated[str, Query(max_length=200)] = "",
    owned: bool | None = None,
    wishlist: Literal["any"] | UUID | None = None,
    rated: HalfStars | None = None,
    play_status: str | None = None,
) -> dict[str, Any]:
    chosen = None if category is None else registry.get(category)
    # A category this server no longer knows is still listed, while something has it.
    unknown = category is not None and chosen is None
    if barcode is not None:
        try:
            barcode = normalise(barcode)
        except BarcodeError as error:
            raise api_error(422, "bad_barcode", str(error)) from None

    detail_filters = read_filters(chosen, filters or [])

    status = read_status(chosen, category, play_status)

    sort_path = None
    if sort == "last_played" and (chosen is None or chosen.plays is None):
        raise api_error(422, "unknown_sort", "There is no such sort")
    if sort not in ("name", "created_at", "year", "price", "last_played", "rating"):
        sorts = {spec.key: spec.path for spec in chosen.sorts} if chosen else {}
        if sort not in sorts:
            raise api_error(422, "unknown_sort", "There is no such sort")
        sort_path = sorts[sort]

    query = store.TitleQuery(
        category=category,
        barcode=barcode,
        owner=None if owner is None else str(owner),
        location_id=None if location_id is None else str(location_id),
        filters=detail_filters,
        sort=sort,
        sort_path=sort_path,
        descending=order == "desc",
        limit=limit,
        offset=offset,
        terms=search.terms(q),
        owned=owned,
        wishlist=None if wishlist is None else str(wishlist),
        viewer=user.id,
        rated=rated,
        status=status,
    )
    with database.read() as connection:
        if unknown and not store.category_used(connection, str(category)):
            raise api_error(422, "unknown_category", "There is no such type")
        items, total = store.find_titles(connection, query)
        items = store.with_summaries(connection, items)
    return {"items": items, "total": total}


@router.get("/titles/{title_id}")
def get_title(title_id: UUID, user: CurrentUser, database: DatabaseDep) -> Record:
    with database.read() as connection:
        title = live_title(connection, str(title_id))
        return title_view(connection, title, user)


def _cover(connection: sqlite3.Connection, title_id: str, photo_id: UUID) -> str:
    """A cover is a live photo of a live copy of the same title."""
    chosen = str(photo_id)
    for copy in store.live_copies(connection, title_id):
        if any(photo["id"] == chosen for photo in store.live_photos(connection, copy["id"])):
            return chosen
    raise api_error(422, "unknown_photo", "That photo is not of this title")


@router.patch("/titles/{title_id}")
def save_title(
    title_id: UUID,
    body: Save,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    changes = submitted(TitleChanges, body.changes)
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        before = writer.current("title", title_id, body.version, body.changes)
        category = _category(registry, before["category"])
        after = {**before}
        for name, value in changes.items():
            if name == "barcodes":
                after[name] = _barcodes(category, value)
            elif name == "details":
                after[name] = _merged_details(category.title_details, before[name], value)
                if after[name] != before[name]:
                    after["details_version"] = category.details_version
            elif name == "cover_photo_id":
                after[name] = None if value is None else _cover(connection, before["id"], value)
            else:
                after[name] = value
        saved = writer.save("title", before, after)
        covers.request(writer, category, before, saved)
        return saved


@router.delete("/titles/{title_id}", status_code=204)
def delete_title(
    title_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        title = writer.current("title", title_id, version, {})
        deletion_id = uuid4().hex
        remove_title(writer, title, deletion_id)
    return deleted(deletion_id)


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
        title = live_title(connection, str(body.title_id))
        category = _category(registry, title["category"])
        writer = Writer(connection, user, clock.now(), registry)
        return create_copy_of(writer, category, title["id"], body, currency)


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
    changes = submitted(CopyChanges, body.changes)
    currency = request.app.state.settings.currency
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        before = writer.current("copy", copy_id, body.version, body.changes)
        category = _category(registry, live_title(connection, before["title_id"])["category"])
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
        return writer.save("copy", before, after)


@router.delete("/copies/{copy_id}", status_code=204)
def delete_copy(
    copy_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        copy = writer.current("copy", copy_id, version, {})
        # A title keeps a copy or a place on a list.
        if len(store.live_copies(connection, copy["title_id"])) == 1 and not store.live_entries(
            connection, copy["title_id"]
        ):
            raise api_error(409, "last_copy", "Delete the title to remove its last copy")
        deletion_id = uuid4().hex
        remove_copy(writer, copy, deletion_id)
    return deleted(deletion_id)


@router.post("/copies/move")
def move_copies(
    body: Move,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> dict[str, list[Record]]:
    """Put many copies somewhere else: all of them, or none."""
    wanted = {str(item.id): item.version for item in body.copies}
    if len(wanted) != len(body.copies):
        raise api_error(422, "repeated_copy", "A copy is listed twice")
    location_id = None if body.location_id is None else str(body.location_id)
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        if location_id is not None:
            location = store.get(connection, "location", location_id)
            if location is None or location["deleted_at"] is not None:
                raise api_error(422, "unknown_location", "There is no such location")
        found = []
        stale = []
        for copy_id, version in wanted.items():
            copy = store.get(connection, "copy", copy_id)
            if copy is None:
                raise api_error(404, "not_found", "There is no such record")
            if copy["version"] != version or copy["deleted_at"] is not None:
                stale.append(copy_id)
            found.append(copy)
        if stale:
            raise api_error(409, "stale_copies", "Someone else changed these first", ids=stale)
        moved = [writer.save("copy", copy, {**copy, "location_id": location_id}) for copy in found]
    return {"copies": moved}


@router.get("/copies")
def list_copies(
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    location_id: Literal["none"] | UUID,
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0, le=10**12)] = 0,
) -> dict[str, Any]:
    """The copies in one location, or in none, with the title of each."""
    place = None if location_id == "none" else str(location_id)
    with database.read() as connection:
        items, total = store.copies_in(connection, place, limit, offset, _nowhere(registry))
    return {"items": items, "total": total}


# Locations


def _nowhere(registry: Registry) -> store.Nowhere:
    return tuple((category.key, category.no_place) for category in registry if category.no_place)


def _check_location_name(connection: sqlite3.Connection, location: Record) -> None:
    if store.location_named(connection, location["name"], besides=location["id"]):
        raise api_error(409, "name_taken", "A location already has that name")


@router.get("/locations")
def list_locations(user: CurrentUser, database: DatabaseDep) -> list[Record]:
    with database.read() as connection:
        return store.list_locations(connection)


@router.get("/locations/counts")
def location_counts(
    user: CurrentUser, database: DatabaseDep, registry: RegistryDep
) -> dict[str, int]:
    with database.read() as connection:
        return store.location_counts(connection, _nowhere(registry))


@router.post("/locations", status_code=201)
def create_location(
    body: NewLocation,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    now = clock.now()
    location = {**fresh(canonical_id(body.id), now), "name": body.name}
    with database.write() as connection:
        _check_location_name(connection, location)
        Writer(connection, user, now, registry).create("location", location)
    return location


@router.patch("/locations/{location_id}")
def save_location(
    location_id: UUID,
    body: Save,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    changes = submitted(LocationChanges, body.changes)
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        before = writer.current("location", location_id, body.version, body.changes)
        after = {**before, **changes}
        _check_location_name(connection, after)
        return writer.save("location", before, after)


@router.delete("/locations/{location_id}", status_code=204)
def delete_location(
    location_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        location = writer.current("location", location_id, version, {})
        if store.location_in_use(connection, location["id"]):
            raise api_error(409, "location_in_use", "Move the copies out of this location first")
        deletion_id = uuid4().hex
        writer.remove("location", location, deletion_id)
    return deleted(deletion_id)


# History


@router.get("/history/{entity_type}/{entity_id}")
def history(
    entity_type: Literal["user", "location", "title", "copy", "play"],
    entity_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
) -> list[Record]:
    with database.read() as connection:
        entries = store.history(connection, entity_type, str(entity_id))
    if not entries:
        raise api_error(404, "not_found", "There is no history for that record")
    return entries
