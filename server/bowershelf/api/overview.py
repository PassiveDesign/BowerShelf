"""What the home and settings pages show."""

from typing import Annotated, Any

from fastapi import APIRouter, Query, Request

from bowershelf import __version__, search, store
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


@router.get("/search")
def search_every_type(
    user: CurrentUser,
    database: DatabaseDep,
    q: Annotated[str, Query(max_length=200)] = "",
) -> dict[str, Any]:
    """What is owned that matches, a few of each category."""
    terms = search.terms(q)
    if not terms:
        return {"groups": []}
    with database.read() as connection:
        return {"groups": store.search_by_category(connection, terms)}


@router.get("/recent")
def recent(user: CurrentUser, database: DatabaseDep, category: str) -> dict[str, Any]:
    """The newest of one category."""
    with database.read() as connection:
        items = store.recent_titles(connection, category)
        return {"items": store.with_summaries(connection, items)}


@router.get("/settings")
def settings(request: Request, user: CurrentUser) -> dict[str, Any]:
    return {
        "version": __version__,
        "currency": request.app.state.settings.currency,
        "photo_max_bytes": PHOTO_MAX_BYTES,
    }
