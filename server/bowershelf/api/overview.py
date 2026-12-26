"""What the home and settings pages show."""

from typing import Any

from fastapi import APIRouter, Request

from bowershelf import __version__, store
from bowershelf.config import PHOTO_MAX_BYTES
from bowershelf.db import DatabaseDep
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


@router.get("/home")
def home(user: CurrentUser, database: DatabaseDep) -> dict[str, Any]:
    with database.read() as connection:
        return {
            "recent": store.with_summaries(connection, store.recent_titles(connection)),
            "counts": store.counts_by_category(connection),
            "wanted": store.wanted_count(connection),
        }


@router.get("/settings")
def settings(request: Request, user: CurrentUser) -> dict[str, Any]:
    return {
        "version": __version__,
        "currency": request.app.state.settings.currency,
        "photo_max_bytes": PHOTO_MAX_BYTES,
    }
