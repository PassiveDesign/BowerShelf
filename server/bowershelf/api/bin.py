"""The bin and undo."""

from typing import Annotated, Any

from fastapi import APIRouter, Query

from bowershelf import bin as deleted_things
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")


@router.get("/bin")
def list_bin(
    user: CurrentUser,
    database: DatabaseDep,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0, le=10**12)] = 0,
) -> dict[str, Any]:
    with database.read() as connection:
        items, total = deleted_things.listing(connection, limit, offset)
    return {"items": items, "total": total}


@router.post("/bin/{deletion_id}/restore")
def restore(
    deletion_id: str,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    with database.write() as connection:
        return deleted_things.restore(Writer(connection, user, clock.now(), registry), deletion_id)
