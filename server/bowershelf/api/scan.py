"""One scan: each service is asked at most once, and only if the answer is not known.

These are POSTs for the same reasons as the searches.
"""

from dataclasses import asdict
from typing import Annotated, cast

from fastapi import APIRouter
from pydantic import StringConstraints

from bowershelf import memory
from bowershelf.api.catalogue import Body
from bowershelf.api.lookups import AccessDep, problem_of
from bowershelf.barcodes import BarcodeError, normalise
from bowershelf.categories.contract import Category, LookupSpec
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.lookups.contract import Access, LookupProblem, Provider, ShopTitles
from bowershelf.lookups.http import image_address
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record

router = APIRouter(prefix="/api/v1")

_Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
_Group = list[tuple[Category, LookupSpec]]


class Scanned(Body):
    code: _Code
    again: bool = False  # ask even if the code is remembered
    shop: bool = True  # whether a shop service may be asked


class ShopOnly(Body):
    code: _Code


def _code(text: str) -> str:
    try:
        return normalise(text)
    except BarcodeError as error:
        raise api_error(422, "bad_barcode", str(error)) from None


def _asked(registry: Registry, code: str) -> tuple[list[_Group], bool]:
    """The lookups for this code, grouped by service, and whether a prefix chose them."""
    specs = [
        (category, spec)
        for category in registry
        for spec in category.lookups
        if spec.scans is not None and spec.provider is not None
    ]
    chosen = [pair for pair in specs if any(code.startswith(p) for p in pair[1].scans or ())]
    claimed = bool(chosen)
    if not claimed:
        chosen = [pair for pair in specs if pair[1].scans == ()]
    groups: dict[str, _Group] = {}
    for category, spec in chosen:
        vendor = cast(Provider, spec.provider).vendor
        groups.setdefault(vendor.key if vendor else spec.key, []).append((category, spec))
    return list(groups.values()), claimed


def _problem(error: LookupProblem) -> Record:
    problem = problem_of(error)
    return {name: problem[name] for name in ("code", "message", "seconds")}


def _ask(access: Access, group: _Group, code: str) -> Record:
    """One service, once, through the first lookup that uses it."""
    spec = group[0][1]
    provider = cast(Provider, spec.provider)
    answer: Record = {
        "lookup": spec.key,
        "label": spec.label,
        "categories": [category.key for category, _ in group],
        "candidates": [],
        "more": False,
        "problem": None,
    }
    try:
        found = provider.search(access, "scan", code)
    except LookupProblem as error:
        return {**answer, "problem": _problem(error)}
    answer["more"] = found.more
    answer["candidates"] = [
        {
            **asdict(item),
            "image": image_address(provider.vendor, item.image) if provider.vendor else None,
            "categories": [
                category.key
                for category, theirs in group
                if theirs.claims is None or theirs.claims(item)
            ],
        }
        for item in found.candidates
    ]
    return answer


def _shops(registry: Registry) -> list[tuple[Category, LookupSpec]]:
    return [
        (category, spec)
        for category in registry
        for spec in category.lookups
        if spec.shop is not None
    ]


def _by_title(registry: Registry) -> list[Record]:
    return [
        {"category": category.key, "lookup": spec.key, "label": spec.label}
        for category, spec in _shops(registry)
    ]


def _shop(access: Access, registry: Registry, code: str, ask: bool) -> Record | None:
    """What the shop services call it. The first title wins; each is asked once."""
    shops: dict[str, ShopTitles] = {
        spec.shop.vendor.key: spec.shop for _, spec in _shops(registry) if spec.shop
    }
    if not shops:
        return None
    first = next(iter(shops.values()))
    answer: Record = {
        "asked": ask,
        "label": first.vendor.label,
        "title": "",
        "categories": [],  # whose thing the shop says it is, if it says
        "problem": None,
    }
    for shop in shops.values() if ask else ():
        try:
            found = shop.find(access, code)
        except LookupProblem as error:
            answer["problem"] = _problem(error)
            continue
        if found.title:
            claiming = [
                category.key
                for category, spec in _shops(registry)
                if spec.shop_claims and spec.shop_claims(found.category)
            ]
            return {
                **answer,
                "label": shop.vendor.label,
                "title": found.title,
                "categories": claiming,
                "problem": None,
            }
    return answer


@router.post("/scan")
def scan(
    body: Scanned,
    user: CurrentUser,
    database: DatabaseDep,
    registry: RegistryDep,
    access: AccessDep,
) -> Record:
    code = _code(body.code)
    answer: Record = {"code": code, "remembered": [], "found": [], "shop": None, "by_title": []}
    if not body.again:
        with database.read() as connection:
            answer["remembered"] = memory.recall(connection, code)
        if answer["remembered"]:
            return answer
    groups, claimed = _asked(registry, code)
    answer["found"] = [_ask(access, group, code) for group in groups]
    if not claimed:
        nothing = all(not one["candidates"] and not one["problem"] for one in answer["found"])
        answer["shop"] = _shop(access, registry, code, ask=body.shop and nothing)
        answer["by_title"] = _by_title(registry)
    return answer


@router.post("/scan/shop")
def scan_shop(
    body: ShopOnly, user: CurrentUser, registry: RegistryDep, access: AccessDep
) -> Record:
    """Only the shop service, when the person says it is one of those things."""
    code = _code(body.code)
    return {"shop": _shop(access, registry, code, ask=True), "by_title": _by_title(registry)}
