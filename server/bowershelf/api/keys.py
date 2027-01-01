"""App keys, as people make and revoke them. A key itself reaches none of this.

Keys are in neither the feed nor the history: phones have no use for them.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Response
from pydantic import Field

from bowershelf.api.accounts import Body, DisplayName
from bowershelf.clock import ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security import app_keys
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


class NewKey(Body):
    name: DisplayName
    permissions: Annotated[list[app_keys.Permission], Field(min_length=1, max_length=2)]


@router.get("/keys")
def list_keys(user: CurrentUser, database: DatabaseDep) -> dict[str, Any]:
    with database.read() as connection:
        return {"items": app_keys.listing(connection)}


@router.post("/keys", status_code=201)
def make_key(
    body: NewKey, user: CurrentUser, database: DatabaseDep, clock: ClockDep
) -> dict[str, Any]:
    """The key is in this answer and nowhere else, ever."""
    with database.write() as connection:
        if app_keys.named(connection, body.name):
            raise api_error(409, "name_taken", "There is already an app key with that name")
        item, key = app_keys.make(connection, user, body.name, body.permissions, clock.now())
    return {**item, "key": key}


@router.delete("/keys/{key_id}", status_code=204)
def revoke_key(key_id: UUID, user: CurrentUser, database: DatabaseDep) -> Response:
    """It stops working with the next request."""
    with database.write() as connection:
        maker = app_keys.owner_of(connection, str(key_id))
        if maker is None:
            raise api_error(404, "not_found", "There is no such app key")
        if maker != user.id and not user.is_admin:
            raise api_error(403, "not_your_key", "Only who made this key can revoke it")
        app_keys.revoke(connection, str(key_id))
    return Response(status_code=204)
