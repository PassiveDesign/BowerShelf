"""Photos of copies: upload, view and delete."""

from typing import Annotated, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse

from bowershelf import store
from bowershelf.api.catalogue import deleted, live_title
from bowershelf.categories.registry import RegistryDep
from bowershelf.clock import ClockDep
from bowershelf.config import PHOTO_MAX_BYTES
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.photos import PhotoStore, Size, process
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record
from bowershelf.writer import Writer

router = APIRouter(prefix="/api/v1")

MAX_PER_COPY = 20


def _photo_store(request: Request) -> PhotoStore:
    return cast(PhotoStore, request.app.state.photos)


PhotoStoreDep = Annotated[PhotoStore, Depends(_photo_store)]


async def _image_body(request: Request, user: CurrentUser) -> bytes:
    """The raw picture, read only for someone signed in and only up to the limit."""
    media = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media not in ("image/jpeg", "image/png"):
        raise api_error(415, "photo_type", "Use a JPEG or PNG photo")
    too_large = api_error(413, "too_large", "A photo can be 25 MB at most")
    length = request.headers.get("content-length", "")
    if length.isdecimal() and int(length) > PHOTO_MAX_BYTES:
        raise too_large
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > PHOTO_MAX_BYTES:
            raise too_large
    return bytes(body)


@router.post("/copies/{copy_id}/photos", status_code=201)
def add_photo(
    copy_id: UUID,
    data: Annotated[bytes, Depends(_image_body)],
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
    photos: PhotoStoreDep,
) -> Record:
    def check() -> None:
        copy = store.get(connection, "copy", str(copy_id))
        if copy is None or copy["deleted_at"] is not None:
            raise api_error(404, "not_found", "There is no such copy")
        live_title(connection, copy["title_id"])
        if store.photo_count(connection, copy["id"]) >= MAX_PER_COPY:
            raise api_error(422, "too_many_photos", "A copy holds 20 photos at most")

    with database.read() as connection:
        check()
    processed = process(data)
    photo_id = str(uuid4())
    try:
        with database.write() as connection:
            check()
            writer = Writer(connection, user, clock.now(), registry)
            photo = {
                **writer.fresh(photo_id),
                "copy_id": str(copy_id),
                "width": processed.width,
                "height": processed.height,
            }
            photos.write(photo_id, processed)
            writer.create("photo", photo)
    except BaseException:
        photos.remove(photo_id)
        raise
    return photo


@router.get("/photos/{photo_id}")
def get_photo(
    photo_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
    photos: PhotoStoreDep,
    size: Size = "large",
) -> FileResponse:
    missing = api_error(404, "not_found", "There is no such photo")
    with database.read() as connection:
        photo = store.get(connection, "photo", str(photo_id))
    if photo is None or photo["deleted_at"] is not None:
        raise missing
    path = photos.path(photo["id"], size)
    if not path.is_file():
        raise missing
    return FileResponse(
        path,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=31536000, immutable"},
    )


@router.delete("/photos/{photo_id}", status_code=204)
def delete_photo(
    photo_id: UUID,
    version: int,
    user: CurrentUser,
    database: DatabaseDep,
    clock: ClockDep,
    registry: RegistryDep,
) -> Response:
    with database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        photo = writer.current("photo", photo_id, version, {})
        deletion_id = uuid4().hex
        writer.remove("photo", photo, deletion_id)
    return deleted(deletion_id)
