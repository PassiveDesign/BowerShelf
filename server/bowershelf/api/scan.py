"""One scan: each service is asked at most once, and only if the answer is not known.

A scan from a type asks that type's own services first, and the others only if those find
nothing. These are POSTs for the same reasons as the searches.
"""

from dataclasses import asdict
from typing import Annotated, cast

from fastapi import APIRouter, Depends, Request
from pydantic import StringConstraints

from bowershelf import memory
from bowershelf.api.catalogue import Body, CategoryKey
from bowershelf.api.lookups import AccessDep, problem_of
from bowershelf.barcodes import BarcodeError, normalise
from bowershelf.categories.contract import Category, LookupSpec
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.lookups.contract import (
    Access,
    LookupProblem,
    Provider,
    Results,
    ShopFind,
    ShopTitles,
)
from bowershelf.lookups.http import image_address
from bowershelf.scan_answers import ScanAnswers
from bowershelf.security.sessions import CurrentUser
from bowershelf.store import Record

router = APIRouter(prefix="/api/v1")

_Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
_Group = list[tuple[Category, LookupSpec]]


def _answers(request: Request) -> ScanAnswers:
    return cast(ScanAnswers, request.app.state.scan_answers)


AnswersDep = Annotated[ScanAnswers, Depends(_answers)]


class Scanned(Body):
    code: _Code
    again: bool = False  # ask even if the code is remembered
    shop: bool = True  # whether a shop service may be asked
    category: CategoryKey | None = None  # where it was scanned from; an unknown one is none


class ShopOnly(Body):
    code: _Code


def _code(text: str) -> str:
    try:
        return normalise(text)
    except BarcodeError as error:
        raise api_error(422, "bad_barcode", str(error)) from None


def _grouped(pairs: _Group) -> dict[str, _Group]:
    """Lookups by the service that answers them, so that each is asked once."""
    groups: dict[str, _Group] = {}
    for category, spec in pairs:
        vendor = cast(Provider, spec.provider).vendor
        groups.setdefault(vendor.key if vendor else spec.key, []).append((category, spec))
    return groups


def _scanning(registry: Registry) -> _Group:
    """The lookups that are ever asked about a scanned code."""
    return [
        (category, spec)
        for category in registry
        for spec in category.lookups
        if spec.scans is not None and spec.provider is not None
    ]


def _starts(spec: LookupSpec, code: str) -> bool:
    return any(code.startswith(prefix) for prefix in spec.scans or ())


def _asked(registry: Registry, code: str) -> tuple[dict[str, _Group], bool]:
    """The lookups for this code, grouped by service, and whether a prefix chose them."""
    specs = _scanning(registry)
    chosen = [pair for pair in specs if _starts(pair[1], code)]
    claimed = bool(chosen)
    if not claimed:
        chosen = [pair for pair in specs if pair[1].scans == ()]
    return _grouped(chosen), claimed


def _own(registry: Registry, code: str, kind: Category | None) -> dict[str, _Group]:
    """The services of one category that can be asked about this code."""
    if kind is None:
        return {}
    usable = [pair for pair in _scanning(registry) if pair[1].scans == () or _starts(pair[1], code)]
    return {
        key: group
        for key, group in _grouped(usable).items()
        if any(category.key == kind.key for category, _ in group)
    }


def _problem(error: LookupProblem) -> Record:
    problem = problem_of(error)
    return {name: problem[name] for name in ("code", "message", "seconds")}


def _ask(
    access: Access, group: _Group, code: str, vendor: str, held: ScanAnswers, again: bool
) -> Record:
    """One service, once, through the first lookup that uses it, unless it just answered."""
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
    said = None if again else held.get(vendor, code)
    if isinstance(said, Results):
        found = said
    else:
        try:
            found = provider.search(access, "scan", code)
        except LookupProblem as error:
            return {**answer, "problem": _problem(error)}
        held.put(vendor, code, found)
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


def _sells(category: Category) -> bool:
    """Whether a shop service helps with this category."""
    return any(spec.shop is not None for spec in category.lookups)


def _find(access: Access, shop: ShopTitles, code: str, held: ScanAnswers, again: bool) -> ShopFind:
    said = None if again else held.get(shop.vendor.key, code)
    if isinstance(said, ShopFind):
        return said
    found = shop.find(access, code)
    held.put(shop.vendor.key, code, found)
    return found


def _shop(
    access: Access,
    registry: Registry,
    code: str,
    ask: bool,
    held: ScanAnswers,
    again: bool = False,
) -> Record | None:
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
            found = _find(access, shop, code, held, again)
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
    held: AnswersDep,
) -> Record:
    code = _code(body.code)
    answer: Record = {"code": code, "remembered": [], "found": [], "shop": None, "by_title": []}
    if not body.again:
        with database.read() as connection:
            answer["remembered"] = memory.recall(connection, code)
        if answer["remembered"]:
            return answer
    kind = registry.get(body.category) if body.category else None
    groups, claimed = _asked(registry, code)

    def ask(vendor: str, group: _Group) -> Record:
        return _ask(access, group, code, vendor, held, body.again)

    def shop_for(wanted: bool) -> Record | None:
        return _shop(access, registry, code, wanted, held, body.again)

    found = {key: ask(key, group) for key, group in _own(registry, code, kind).items()}
    clean = all(not one["problem"] for one in found.values())
    known = any(one["candidates"] for one in found.values())
    shop: Record | None = None
    if kind is not None and not known and not claimed and _sells(kind):
        shop = shop_for(body.shop and clean)
        # The shop has found it when it says it is this type's thing, or does not say whose.
        known = bool(
            shop and shop["title"] and (not shop["categories"] or kind.key in shop["categories"])
        )
    if not known:
        found |= {key: ask(key, group) for key, group in groups.items() if key not in found}
    if not claimed:
        if shop is None or not shop["asked"]:
            nothing = all(not one["candidates"] and not one["problem"] for one in found.values())
            shop = shop_for(body.shop and nothing)
        answer["by_title"] = _by_title(registry)
    answer["found"], answer["shop"] = list(found.values()), shop
    return answer


@router.post("/scan/shop")
def scan_shop(
    body: ShopOnly,
    user: CurrentUser,
    registry: RegistryDep,
    access: AccessDep,
    held: AnswersDep,
) -> Record:
    """Only the shop service, when the person says it is one of those things."""
    code = _code(body.code)
    return {
        "shop": _shop(access, registry, code, True, held),
        "by_title": _by_title(registry),
    }
