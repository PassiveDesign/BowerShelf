"""Downloads of the collection."""

from collections.abc import Generator
from pathlib import Path
from typing import Any, cast

import anyio
from fastapi import APIRouter, Request
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from starlette.types import Receive, Scope, Send

from bowershelf import export
from bowershelf.categories.registry import RegistryDep
from bowershelf.config import zone
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


class Download(StreamingResponse):
    """Frees what the source holds, also when the phone goes away half-way.

    Starlette leaves such a generator open until it is collected.
    """

    def __init__(
        self, source: Generator[bytes], held: export.Export, media_type: str, name: str
    ) -> None:
        super().__init__(
            source,
            media_type=media_type,
            headers={
                "Content-Disposition": f'attachment; filename="{name}"',
                "Cache-Control": "no-store",
            },
        )
        self._source = source
        self._held = held

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await run_in_threadpool(self._close)

    def _close(self) -> None:
        self._source.close()
        self._held.close()  # a source never started has nothing that would


def _start(request: Request) -> export.Export:
    state = request.app.state
    try:
        return export.Export(
            cast(Path, state.settings.config_dir), state.exports, state.registry, state.clock.now()
        )
    except export.Busy:
        raise api_error(
            409, "export_busy", "Two downloads are being made. Try again when one is done"
        ) from None
    except export.NoRoom as error:
        raise api_error(507, "no_room", str(error)) from None


def _date(request: Request, held: export.Export) -> str:
    return held.now.astimezone(zone(request.app.state.settings.time_zone)).date().isoformat()


@router.get("/export")
def what_there_is(
    request: Request, user: CurrentUser, database: DatabaseDep, registry: RegistryDep
) -> dict[str, Any]:
    with database.read() as connection:
        titles = dict(
            connection.execute(
                "SELECT category, COUNT(*) FROM titles WHERE deleted_at IS NULL GROUP BY category"
            ).fetchall()
        )
        photos = connection.execute(
            "SELECT p.id FROM photos p JOIN copies c ON c.id = p.copy_id"
            " JOIN titles t ON t.id = c.title_id WHERE p.deleted_at IS NULL"
            " AND c.deleted_at IS NULL AND t.deleted_at IS NULL"
        ).fetchall()
    size = 0
    for row in photos:
        file = request.app.state.photos.path(row[0], "large")
        size += file.stat().st_size if file.is_file() else 0
    return {
        "titles": sum(titles.values()),
        "photos": len(photos),
        "bytes": size,
        "busy": request.app.state.exports.busy,
        "categories": [
            {"key": category.key, "label": category.label, "titles": titles.get(category.key, 0)}
            for category in registry
        ],
    }


@router.get("/export/everything.zip")
def everything(request: Request, user: CurrentUser) -> Download:
    held = _start(request)
    source = export.everything(held, request.app.state.photos, held.now)
    name = f"bowershelf-{_date(request, held)}.zip"
    return Download(source, held, "application/zip", name)


@router.get("/export/{key}.csv")
def category(request: Request, user: CurrentUser, key: str, registry: RegistryDep) -> Download:
    found = registry.get(key)
    if found is None:
        raise api_error(404, "unknown_category", "There is no such category")
    held = _start(request)
    name = f"bowershelf-{found.key}-{_date(request, held)}.csv"
    return Download(export.category_csv(held, found), held, "text/csv; charset=utf-8", name)
