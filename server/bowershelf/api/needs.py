"""What waits for a person: saved barcodes, and records that may be the same thing."""

import sqlite3
from typing import Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Response

from bowershelf import store
from bowershelf.api.catalogue import deleted
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")


@router.get("/scans")
def list_scans(user: CurrentUser, database: DatabaseDep) -> dict[str, list[Record]]:
    with database.read() as connection:
        return {"items": store.live_scans(connection)}


@router.delete("/scans/{scan_id}", status_code=204)
def dismiss_scan(
    scan_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        scan = writer.current("scan", scan_id, version, {})
        deletion_id = uuid4().hex
        writer.remove("scan", scan, deletion_id)
    return deleted(deletion_id)


def _side(connection: sqlite3.Connection, kind: str, record_id: str) -> dict[str, Any]:
    """Enough about one of the two to name it and open it."""
    copy = store.get(connection, "copy", record_id) if kind == "copy" else None
    title = store.get(connection, "title", copy["title_id"] if copy else record_id)
    assert title is not None  # noqa: S101 - only flags with both records live are listed
    return {
        "id": record_id,
        "title_id": title["id"],
        "name": title["name"],
        "category": title["category"],
        "owner": copy["owner"] if copy else None,
    }


@router.get("/duplicates")
def list_duplicates(user: CurrentUser, database: DatabaseDep) -> dict[str, list[Record]]:
    with database.read() as connection:
        return {
            "items": [
                {
                    **flag,
                    "first": _side(connection, flag["kind"], flag["first_id"]),
                    "second": _side(connection, flag["kind"], flag["second_id"]),
                }
                for flag in store.live_duplicates(connection)
            ]
        }


@router.delete("/duplicates/{duplicate_id}", status_code=204)
def keep_both(
    duplicate_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    """Take the flag away. The two records stay as they are."""
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        flag = writer.current("duplicate", duplicate_id, version, {})
        writer.remove("duplicate", flag, uuid4().hex)
    return Response(status_code=204)
