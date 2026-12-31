"""What each person says about a title: a rating, and for some types a status.

Each is one record per title and person, for ever; taken back, it holds nothing. A route
only ever writes the signed-in person's own, so there is no way to write another's.
"""

from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter
from pydantic import Field, StringConstraints

from bowershelf import store
from bowershelf.api.catalogue import Body, live_title
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep, format_time
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")

Seen = Annotated[int, Field(ge=0)]  # the version that was seen, 0 for none


class Rating(Body):
    version: Seen
    half_stars: Annotated[int, Field(ge=1, le=10)] | None


class Status(Body):
    version: Seen
    status: Annotated[str, StringConstraints(max_length=64)] | None


def _stale(current: Record | None, field: str, yours: object) -> None:
    theirs = None if current is None else current[field]
    raise api_error(
        409,
        "stale_version",
        "This was changed on another device",
        current=current,
        yours={field: yours},
        conflicts=[{"field": field, "current": theirs, "yours": yours}],
    )


def _say(
    writer: Writer,
    kind: Literal["rating", "status"],
    title_id: str,
    version: int,
    fields: Record,
    **also: Any,
) -> Record:
    """Write the signed-in person's own, if what was seen is what there is.

    A stale save that asks for what is already so writes nothing: a lost reply can be sent
    again. ``also`` is written with every save that is not stale, changed or not.
    """
    ((field, value),) = fields.items()
    current = store.mine(writer.connection, kind, title_id, writer.user.id)
    if version != (0 if current is None else current["version"]):
        if current is None or current[field] != value:
            _stale(current, field, value)
        assert current is not None  # noqa: S101 - _stale raised
        return current
    if current is not None:
        return writer.save(kind, current, {**current, **fields, **also})
    made = {
        **writer.fresh(str(uuid4())),
        "title_id": title_id,
        "user_id": writer.user.id,
        **fields,
        **also,
    }
    writer.create(kind, made)
    return made


@router.put("/titles/{title_id}/rating")
def rate(
    title_id: UUID,
    body: Rating,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    """Any type, one this server does not know included."""
    with database.write() as connection:
        title = live_title(connection, str(title_id))
        writer = Writer(connection, user, clock.now(), registry)
        if (
            body.version == 0
            and body.half_stars is None
            and store.mine(connection, "rating", title["id"], user.id) is None
        ):
            return {"title_id": title["id"], "user_id": user.id, "half_stars": None, "version": 0}
        return _say(writer, "rating", title["id"], body.version, {"half_stars": body.half_stars})


@router.put("/titles/{title_id}/status")
def set_status(
    title_id: UUID,
    body: Status,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Record:
    now = clock.now()
    with database.write() as connection:
        title = live_title(connection, str(title_id))
        category = registry.get(title["category"])
        if category is None or not category.statuses:
            raise api_error(422, "no_statuses", "This type has no statuses")
        if body.status is not None and body.status not in {s.key for s in category.statuses}:
            raise api_error(422, "unknown_status", "There is no such status")
        writer = Writer(connection, user, now, registry)
        # Said again, even the same word, is said now: "played since" counts from then.
        return _say(
            writer,
            "status",
            title["id"],
            body.version,
            {"status": body.status},
            set_at=format_time(now),
        )
