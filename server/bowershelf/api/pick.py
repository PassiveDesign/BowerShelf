"""Which titles one can be picked from. The page does the picking and remembers it.

Nothing here knows what somebody has been shown: that stays on their device.
"""

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query

from bowershelf import search, store
from bowershelf.api.catalogue import FilterText, HalfStars, Owner, read_filters, read_status
from bowershelf.categories.contract import Category, PickSpec
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


def _picking(registry: Registry, key: str) -> tuple[Category, PickSpec]:
    category = registry.get(key)
    if category is None:
        raise api_error(422, "unknown_category", "There is no such type")
    if category.pick is None:
        raise api_error(422, "no_picker", "There is no picker for that type")
    return category, category.pick


@router.get("/pick/titles")
def pick_titles(
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    category: str,
    owner: Owner | None = None,
    location_id: UUID | None = None,
    filters: Annotated[list[FilterText] | None, Query(alias="filter", max_length=20)] = None,
    q: Annotated[str, Query(max_length=200)] = "",
    rated: HalfStars | None = None,
    play_status: str | None = None,
) -> dict[str, Any]:
    """Every owned title that matches, once each, however many copies it has."""
    chosen, pick = _picking(registry, category)
    query = store.TitleQuery(
        category=category,
        owner=None if owner is None else str(owner),
        location_id=None if location_id is None else str(location_id),
        filters=read_filters(chosen, filters or []),
        terms=search.terms(q),
        owned=True,
        viewer=user.id,
        rated=rated,
        status=read_status(chosen, category, play_status),
    )
    with database.read() as connection:
        ids, last_played, skipped, left_out = store.pickable(connection, query, pick.leaves_out)
    return {"ids": ids, "last_played": last_played, "skipped": skipped, "left_out": left_out}


@router.get("/pick/offers")
def pick_offers(
    user: CurrentUser, database: DatabaseDep, registry: RegistryDep, category: str
) -> dict[str, Any]:
    """The choices there are. Filters that compare numbers have fixed ones, so are not here."""
    chosen, pick = _picking(registry, category)
    wanted = [
        (spec.key, spec.scope, spec.path)
        for spec in chosen.filters
        if spec.key in pick.filters and spec.match == "equals"
    ]
    with database.read() as connection:
        return store.offers(connection, category, wanted, pick.leaves_out)
