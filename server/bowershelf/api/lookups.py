"""Asking the vendors. These only ever suggest: nothing here writes a record.

The searches are POSTs so that another site cannot spend the quota, and so that what was
searched for stays out of access logs.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from typing import Annotated, Any, cast
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import StringConstraints, ValidationError

from bowershelf import covers, store
from bowershelf.api.catalogue import Body, CategoryKey, live_title
from bowershelf.categories.contract import Category, LookupSpec
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.lookups.contract import (
    Access,
    BadQuery,
    Busy,
    LookupProblem,
    NotConfigured,
    NotFound,
    Provider,
    Refused,
    UsedUp,
    Vendor,
)
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record

router = APIRouter(prefix="/api/v1")

_Short = Annotated[str, StringConstraints(max_length=64)]
_Asked = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
_Ref = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


def _access(request: Request) -> Access:
    return cast(Access, request.app.state.lookups)


AccessDep = Annotated[Access, Depends(_access)]


class Search(Body):
    category: CategoryKey
    lookup: _Short
    by: _Short
    text: _Asked


class Details(Body):
    category: CategoryKey
    lookup: _Short
    ref: _Ref


class Fetch(Body):
    category: CategoryKey
    lookup: _Short
    ref: _Ref
    fresh: bool = False


_PROBLEMS: tuple[tuple[type[LookupProblem], int, str], ...] = (
    (NotConfigured, 409, "lookup_not_configured"),
    (BadQuery, 422, "bad_lookup"),
    (NotFound, 404, "not_found"),
    (UsedUp, 503, "lookup_used_up"),
    (Busy, 503, "lookup_busy"),
    (Refused, 502, "lookup_refused"),
    (LookupProblem, 502, "lookup_failed"),
)


def problem_of(error: LookupProblem) -> dict[str, Any]:
    """A vendor's trouble in this API's words. ``seconds`` is how long to wait, if at all."""
    status, code = next(
        (status, code) for kind, status, code in _PROBLEMS if isinstance(error, kind)
    )
    seconds = error.seconds if isinstance(error, Busy) else None
    return {"status": status, "code": code, "message": str(error), "seconds": seconds}


@contextmanager
def answering() -> Iterator[None]:
    """A vendor's trouble as this API's error."""
    try:
        yield
    except LookupProblem as error:
        problem = problem_of(error)
        status, code, message = problem["status"], problem["code"], problem["message"]
        if problem["seconds"] is None:
            raise api_error(status, code, message) from None
        seconds = problem["seconds"]
        headers = {"Retry-After": str(seconds)}
        raise api_error(status, code, message, headers=headers, seconds=seconds) from None


def _lookup(registry: Registry, category_key: str, key: str) -> tuple[Category, LookupSpec]:
    category = registry.get(category_key)
    if category is None:
        raise api_error(422, "unknown_category", "There is no such type")
    for spec in category.lookups:
        if spec.key == key and spec.provider is not None:
            return category, spec
    raise api_error(422, "unknown_lookup", "There is no such lookup")


@router.post("/lookups/search")
def search(body: Search, user: CurrentUser, registry: RegistryDep, access: AccessDep) -> Record:
    _, spec = _lookup(registry, body.category, body.lookup)
    provider = cast(Provider, spec.provider)
    if body.by not in spec.inputs:
        raise api_error(422, "bad_lookup", "That lookup cannot be searched that way")
    with answering():
        found = provider.search(access, body.by, body.text)
    return {
        "candidates": [
            {**asdict(item), "image": registry.image(provider.vendor, item.image)}
            for item in found.candidates
        ],
        "more": found.more,
    }


@router.post("/lookups/details")
def details(body: Details, user: CurrentUser, registry: RegistryDep, access: AccessDep) -> Record:
    """What tells one candidate from the others. One release for each call."""
    _, spec = _lookup(registry, body.category, body.lookup)
    if spec.compare is None:
        raise api_error(422, "bad_lookup", "That lookup cannot be compared")
    with answering():
        return asdict(spec.compare(access, body.ref))


@router.post("/lookups/fetch")
def fetch(body: Fetch, user: CurrentUser, registry: RegistryDep, access: AccessDep) -> Record:
    category, spec = _lookup(registry, body.category, body.lookup)
    provider = cast(Provider, spec.provider)
    with answering():
        found = provider.fetch(access, body.ref, body.fresh)
    try:
        details = category.title_details.model_validate(found.details)
    except ValidationError:
        raise api_error(502, "lookup_failed", "The reply does not fit this type") from None
    return {
        "ref": found.ref,
        "link": found.link,
        "draft": {
            "name": found.name,
            "year": found.year,
            "barcodes": found.barcodes,
            "details": details.model_dump(mode="json", exclude_none=True),
        },
        "image": registry.image(provider.vendor, found.image),
    }


def _service(registry: Registry, access: Access, vendor: Vendor) -> Record:
    """Whether a service can be used. It names variables and never shows a value."""
    state = access.web.state(vendor)
    saved = [c.stores_covers for c in registry if c.cover_setting == vendor.key]
    return {
        "key": vendor.key,
        "label": vendor.label,
        "needs": list(vendor.needs),
        "configured": state != "no_key",
        "state": state,
        "notice": vendor.notice,
        "page": vendor.page,
        "stores_covers": any(saved) if saved else None,  # None: there is no setting for it
    }


@router.get("/lookups")
def services(user: CurrentUser, registry: RegistryDep, access: AccessDep) -> list[Record]:
    return [_service(registry, access, vendor) for vendor in registry.vendors()]


@router.post("/lookups/{vendor}/check")
def check(vendor: str, user: CurrentUser, registry: RegistryDep, access: AccessDep) -> Record:
    found = next((item for item in registry.vendors() if item.key == vendor), None)
    if found is None:
        raise api_error(404, "not_found", "There is no such service")
    try:
        found.probe(access.web)
    except LookupProblem:
        pass  # the state says what happened
    return _service(registry, access, found)


@router.get("/titles/{title_id}/live-image")
def live_image(
    title_id: UUID,
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    access: AccessDep,
) -> dict[str, Any] | None:
    """A vendor's picture to show while online, when there is nothing of our own."""
    with database.read() as connection:
        title = live_title(connection, str(title_id))
        has_cover = store.summaries(connection, [title["id"]])[title["id"]]["cover"] is not None
        removed = covers.refused(connection, title["id"])
    category = registry.get(title["category"])
    if has_cover or category is None:
        return None
    for spec in category.lookups:
        if spec.key == removed:  # else a picture somebody removed comes straight back, live
            continue
        if spec.provider is None or spec.ref is None:
            continue
        ref = spec.ref(title["details"])
        if ref is None:
            continue
        vendor = spec.provider.vendor
        if vendor is not None and not registry.shows_pictures(vendor):
            continue  # before the call: there would be nothing to show for it
        try:
            found = spec.provider.fetch(access, ref, False)
        except LookupProblem:
            continue
        url = registry.image(vendor, found.image)
        if url is not None:
            return {"url": url, "link": found.link}
    return None
