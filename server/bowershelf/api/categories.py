"""What the client needs to know about each category."""

from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, Request

from bowershelf import store
from bowershelf.categories.contract import Category, LookupSpec
from bowershelf.categories.registry import Registry, RegistryDep
from bowershelf.db import DatabaseDep
from bowershelf.errors import api_error
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


def _pictures(registry: Registry, spec: LookupSpec) -> bool:
    vendor = None if spec.provider is None else spec.provider.vendor
    return vendor is not None and registry.shows_pictures(vendor)


def describe(
    category: Category, registry: Registry, has_key: Callable[[str], bool] = lambda name: False
) -> dict[str, Any]:
    """``has_key``: whether a lookup key's variable is set here."""
    return {
        "key": category.key,
        "label": category.label,
        "details_version": category.details_version,
        "allows_stacks": category.allows_stacks,
        "barcodes": category.barcodes,
        "stores_covers": category.stores_covers,
        # By hand: a provider is code, not something to send.
        "lookups": [
            {
                "key": spec.key,
                "label": spec.label,
                "inputs": spec.inputs,
                "compare": spec.compare is not None,
                "scans": spec.scans,
                "by_title": spec.shop is not None,
                "pictures": _pictures(registry, spec),
            }
            for spec in category.lookups
        ],
        "imports": [
            {"key": spec.key, "label": spec.label, "hint": spec.hint} for spec in category.imports
        ],
        "accounts": [
            {
                "key": spec.key,
                "label": spec.label,
                "hint": spec.hint,
                "service": spec.vendor.key,
                "account_label": spec.account_label,
                "library": spec.library is not None,
                "statement": spec.statement,
                "only_with_key": spec.only_with_key,
                "configured": all(has_key(name) for name in spec.vendor.needs),
            }
            for spec in category.accounts
        ],
        "filters": [asdict(spec) for spec in category.filters],
        "sorts": [asdict(spec) for spec in category.sorts],
        "pick": None if category.pick is None else asdict(category.pick),
        "plays": None if category.plays is None else asdict(category.plays),
        "statuses": [asdict(spec) for spec in category.statuses],
        "no_place": category.no_place,
        "views": asdict(category.views),
        "people": category.people,
        "title_schema": category.title_details.model_json_schema(),
        "copy_schema": category.copy_details.model_json_schema(),
    }


@router.get("/categories")
def categories(request: Request, user: CurrentUser, registry: RegistryDep) -> list[dict[str, Any]]:
    keys = request.app.state.settings.lookup_keys
    return [
        describe(category, registry, lambda name: bool(keys.get(name))) for category in registry
    ]


@router.get("/categories/{key}/values/{filter_key}")
def values(
    key: str, filter_key: str, user: CurrentUser, database: DatabaseDep, registry: RegistryDep
) -> list[dict[str, Any]]:
    """The values a filter can usefully offer."""
    category = registry.get(key)
    specs = {spec.key: spec for spec in category.filters} if category else {}
    if filter_key not in specs:
        raise api_error(404, "not_found", "There is no such filter")
    spec = specs[filter_key]
    with database.read() as connection:
        return store.filter_values(connection, key, spec.scope, spec.path)
