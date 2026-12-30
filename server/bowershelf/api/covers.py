"""Stored covers: showing one, and asking for one again."""

from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse

from bowershelf import covers, store
from bowershelf.api.catalogue import live_title
from bowershelf.api.lookups import AccessDep
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.photos import Size
from bowershelf.security.sessions import CurrentUser
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")


def _covers(request: Request) -> covers.Covers:
    return cast(covers.Covers, request.app.state.covers)


CoversDep = Annotated[covers.Covers, Depends(_covers)]


@router.get("/covers")
def cover_counts(
    user: CurrentUser, database: DatabaseDep, registry: RegistryDep, stored: CoversDep
) -> dict[str, Any]:
    with database.read() as connection:
        away = stored.unreachable(connection)
        return {**covers.counts(connection, registry), "unreachable": away}


@router.get("/covers/{cover_id}")
def get_cover(
    cover_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
    stored: CoversDep,
    size: Size = "large",
) -> FileResponse:
    missing = api_error(404, "not_found", "There is no such cover")
    with database.read() as connection:
        cover = store.get(connection, "cover", str(cover_id))
    if cover is None or cover["deleted_at"] is not None:
        raise missing
    path = stored.files.path(cover["id"], size)
    if not path.is_file():
        raise missing
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


@router.delete("/covers/{cover_id}", status_code=204)
def remove_cover(
    cover_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    """A cover's id is never used again, so no version is asked for."""
    with database.write() as connection:
        cover = store.get(connection, "cover", str(cover_id))
        if cover is None or cover["deleted_at"] is not None:
            raise api_error(404, "not_found", "There is no such cover")
        covers.remove_by_hand(Writer(connection, user, clock.now(), registry), cover)
    return Response(status_code=204)


@router.post("/titles/{title_id}/cover", status_code=202)
def look_for_cover(
    title_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
    access: AccessDep,
    stored: CoversDep,
) -> Response:
    """Look again from the start."""
    nowhere = api_error(409, "no_cover_source", "There is nowhere to get a cover from")
    with database.read() as connection:
        reference = covers.reference(registry, live_title(connection, str(title_id)))
    if reference is None:
        raise nowhere
    reference.source.forget(access, reference.ref)  # writes, so not inside a transaction
    with database.write() as connection:
        title = live_title(connection, str(title_id))
        if covers.reference(registry, title) is None:
            raise nowhere
        covers.allow(connection, title["id"])
        covers.queue(connection, title["id"], user.id, int(clock.now().timestamp()))
    stored.ask(title["category"], title["id"])  # once the job can be seen
    return Response(status_code=202)
