"""Things added on a phone, sent later, and safe to send again (hard problem 4).

A person's history keeps a row for everything ever written, so a resend is recognised
even after the record was deleted and purged. Each entry is its own transaction: one bad
entry never refuses the others, and what was added before a failure stays added.
"""

import logging
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, Request
from pydantic import Field, ValidationError

from bowershelf import duplicates, store
from bowershelf.api.catalogue import (
    Barcode,
    Body,
    NewCopy,
    NewCopyOfTitle,
    NewTitle,
    Notes,
    Owner,
    create_copy_of,
    create_entry,
    live_title,
    write_title,
)
from bowershelf.api.plays import NewPlay, create_play
from bowershelf.api.wishlist import NewEntry
from bowershelf.barcodes import BarcodeError, normalise
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.config import Settings
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import SHARED, Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")

logger = logging.getLogger("bowershelf")

MAX_ENTRIES = 100
# The kinds that can be queued. Each is also the name of what history records.
_TYPES = frozenset({"title", "copy", "wishlist", "scan", "play"})


class Addition(Body):
    type: str = Field(max_length=32)
    id: UUID
    data: dict[str, Any]  # checked entry by entry


class Additions(Body):
    user_id: UUID  # who queued them
    entries: list[Addition] = Field(min_length=1, max_length=MAX_ENTRIES)


class FromScan(Body):
    scan_id: UUID | None = None  # the saved barcode this completes


class CopyExtras(FromScan):
    seen: list[UUID] | None = Field(None, max_length=1000)  # the copies the phone knew


class NewScan(Body):
    code: Barcode
    owner: Owner
    note: Notes | None = None


def _result(record_id: str, status: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": record_id,
        "status": status,
        "code": None,
        "message": None,
        "errors": [],
        "notes": [],
        "possible_duplicates": [],
        **extra,
    }


def _required(record_id: UUID | None) -> None:
    """Without its own ID, a nested record could not be told apart from a resend."""
    if record_id is None:
        raise api_error(422, "id_required", "Every copy and wish needs its own ID")


def _keep_location(writer: Writer, copy: NewCopy, notes: list[str]) -> None:
    """A location deleted since the copy was queued is left off, not a reason to refuse."""
    if copy.location_id is None:
        return
    location = store.get(writer.connection, "location", str(copy.location_id))
    if location is None or location["deleted_at"] is not None:
        copy.location_id = None
        if "location_gone" not in notes:
            notes.append("location_gone")


def _flag(writer: Writer, kind: str, older: str, newer: str) -> None:
    flag = {**writer.fresh(str(uuid4())), "kind": kind, "first_id": older, "second_id": newer}
    writer.create("duplicate", flag)


def _finish_scan(writer: Writer, scan_id: UUID | None, title_id: str) -> None:
    if scan_id is None:
        return
    scan = store.get(writer.connection, "scan", str(scan_id))
    if scan is not None and scan["deleted_at"] is None:
        writer.remove("scan", {**scan, "title_id": title_id}, uuid4().hex)


def _title(
    writer: Writer, registry: Registry, settings: Settings, entry: Addition, result: Record
) -> None:
    data = dict(entry.data)
    extras = FromScan.model_validate({k: data.pop(k) for k in ("scan_id",) if k in data})
    body = NewTitle.model_validate({**data, "id": entry.id})
    for copy in body.copies:
        _required(copy.id)
        _keep_location(writer, copy, result["notes"])
    if body.wishlist is not None:
        _required(body.wishlist.id)
    title = write_title(writer, registry, body, settings.currency)
    category = registry.get(title["category"])
    assert category is not None  # noqa: S101 - just written
    for other in duplicates.same_titles(writer.connection, category, title):
        _flag(writer, "title", other, title["id"])
        result["possible_duplicates"].append(other)
    _finish_scan(writer, extras.scan_id, title["id"])


def _copy(
    writer: Writer, registry: Registry, settings: Settings, entry: Addition, result: Record
) -> None:
    data = dict(entry.data)
    extras = CopyExtras.model_validate({k: data.pop(k) for k in ("scan_id", "seen") if k in data})
    body = NewCopyOfTitle.model_validate({**data, "id": entry.id})
    title = live_title(writer.connection, str(body.title_id))
    category = registry.get(title["category"])
    if category is None:
        raise api_error(422, "unknown_category", "There is no such type")
    _keep_location(writer, body, result["notes"])
    before = store.live_copies(writer.connection, title["id"])
    copy = create_copy_of(writer, category, title["id"], body, settings.currency)
    if extras.seen is not None:
        seen = {str(copy_id) for copy_id in extras.seen}
        for other in before:
            if other["owner"] == copy["owner"] and other["id"] not in seen:
                _flag(writer, "copy", other["id"], copy["id"])
                result["possible_duplicates"].append(other["id"])
    _finish_scan(writer, extras.scan_id, title["id"])


def _wish(
    writer: Writer, registry: Registry, settings: Settings, entry: Addition, result: Record
) -> None:
    data = dict(entry.data)
    extras = FromScan.model_validate({k: data.pop(k) for k in ("scan_id",) if k in data})
    body = NewEntry.model_validate({**data, "id": entry.id})
    title = live_title(writer.connection, str(body.title_id))
    create_entry(writer, title["id"], body, settings.currency)
    _finish_scan(writer, extras.scan_id, title["id"])


def _scan(
    writer: Writer, registry: Registry, settings: Settings, entry: Addition, result: Record
) -> None:
    body = NewScan.model_validate(entry.data)
    try:
        code = normalise(body.code)
    except BarcodeError as error:
        raise api_error(422, "bad_barcode", str(error)) from None
    owner = str(body.owner)
    if owner != SHARED and not store.user_exists(writer.connection, owner):
        raise api_error(422, "unknown_owner", "The owner is not one of the people here")
    writer.create(
        "scan",
        {
            **writer.fresh(str(entry.id)),
            "user_id": writer.user.id,
            "code": code,
            "owner": owner,
            "note": body.note,
            "title_id": None,
        },
    )


def _play(
    writer: Writer, registry: Registry, settings: Settings, entry: Addition, result: Record
) -> None:
    body = NewPlay.model_validate({**entry.data, "id": entry.id})
    title = live_title(writer.connection, str(body.title_id))
    create_play(writer, registry.get(title["category"]), body, True, settings.time_zone)


_ADD = {"title": _title, "copy": _copy, "wishlist": _wish, "scan": _scan, "play": _play}


def _refusal(record_id: str, error: HTTPException | ValidationError) -> dict[str, Any]:
    if isinstance(error, ValidationError):
        errors = [
            {"field": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
            for item in error.errors()
        ]
        return _result(
            record_id,
            "refused",
            code="invalid",
            message="Some of this is not valid",
            errors=errors,
        )
    detail: Any = error.detail
    return _result(
        record_id,
        "refused",
        code=detail["code"],
        message=detail["message"],
        errors=detail.get("errors", []),
    )


@router.post("/sync/additions")
def add_queued(
    body: Additions,
    request: Request,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> dict[str, list[dict[str, Any]]]:
    if str(body.user_id) != user.id:
        raise api_error(409, "wrong_person", "Those were added by someone else")
    settings = request.app.state.settings
    results = []
    without: set[str] = set()  # titles in this request that did not get through
    for entry in body.entries:
        record_id = str(entry.id)
        if entry.type not in _TYPES:
            results.append(
                _result(
                    record_id,
                    "refused",
                    code="unknown_type",
                    message="This server cannot add that",
                )
            )
            continue
        result = _result(record_id, "added")
        try:
            with database.write() as connection:
                writer = Writer(connection, user, clock.now(), registry)
                if store.seen_before(connection, entry.type, record_id):
                    result = _result(record_id, "already")
                elif str(entry.data.get("title_id")).lower() in without:
                    result = _result(
                        record_id,
                        "failed",
                        code="title_waiting",
                        message="Its title has not been added yet",
                    )
                else:
                    _ADD[entry.type](writer, registry, settings, entry, result)
        except (HTTPException, ValidationError) as error:
            result = _refusal(record_id, error)
        except Exception:
            logger.exception("A queued addition could not be saved")
            result = _result(
                record_id, "failed", code="failed", message="It could not be saved. Try again"
            )
        if entry.type == "title" and result["status"] in ("failed", "refused"):
            without.add(record_id)
        results.append(result)
    return {"results": results}
