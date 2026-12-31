"""The list of categories. Adding one is one folder and one line here."""

import importlib
import re
from collections.abc import Iterable, Iterator
from dataclasses import replace
from typing import Annotated, Any, cast

from fastapi import Depends, Request

from bowershelf.categories.contract import Category
from bowershelf.lookups.contract import Vendor
from bowershelf.lookups.http import image_address

MODULES = [
    "bowershelf.categories.vinyl",
    "bowershelf.categories.cd",
    "bowershelf.categories.book",
    "bowershelf.categories.video_game",
    "bowershelf.categories.board_game",
    "bowershelf.categories.magic",
]

CORE_TITLE_FIELDS = frozenset({"name", "year", "barcodes"})
CORE_COPY_FIELDS = frozenset(
    {
        "owner",
        "location_id",
        "quantity",
        "price_cents",
        "currency",
        "purchase_date",
        "bought_from",
        "notes",
    }
)
CORE_SORTS = frozenset({"name", "created_at", "year", "price", "last_played", "rating"})
_KEY = re.compile(r"[a-z][a-z0-9_]*")


class RegistryError(ValueError):
    """A category module breaks the contract."""


# A string with any of these cannot be arbitrarily long.
_BOUNDS = frozenset({"maxLength", "enum", "const", "format", "pattern"})


def _unbounded(node: Any) -> bool:
    """Whether a JSON schema, its definitions included, accepts text or a list of any length."""
    if isinstance(node, list):
        return any(_unbounded(item) for item in node)
    if not isinstance(node, dict):
        return False
    kind = node.get("type")
    if kind == "string" and not _BOUNDS & set(node):
        return True
    if kind == "array" and "maxItems" not in node:
        return True
    return any(_unbounded(item) for item in node.values())


Columns = list[tuple[str, str]]  # each a field and the name of its column


def export_columns(category: Category) -> tuple[Columns, Columns]:
    """The category's own columns of an export, for the title and for a copy.

    The core's fields have columns of their own. Order as in the views.
    """

    def named(fields: tuple[str, ...], known: Iterable[str]) -> Columns:
        own = set(known)
        return [
            (key, category.column_names.get(key, key.replace("_", " ").capitalize()))
            for key in fields
            if key in own
        ]

    return (
        named(category.views.detail_fields, category.title_details.model_fields),
        named(category.views.copy_fields, category.copy_details.model_fields),
    )


def _check(category: Category) -> None:
    if not _KEY.fullmatch(category.key):
        raise RegistryError(f"Bad category key: {category.key!r}")
    title = set(category.title_details.model_fields)
    copy = set(category.copy_details.model_fields)
    all_title = title | CORE_TITLE_FIELDS
    all_copy = copy | CORE_COPY_FIELDS
    views = category.views
    for where, names, known in (
        ("list view", views.list_fields, all_title),
        ("detail view", views.detail_fields, all_title),
        ("copy view", views.copy_fields, all_copy),
        ("add form", views.form_fields, all_title | all_copy),
    ):
        unknown = set(names) - known
        if unknown:
            raise RegistryError(f"{category.key}: {where} names unknown fields {sorted(unknown)}")
    for spec in category.filters:
        if spec.path not in (title if spec.scope == "title" else copy):
            raise RegistryError(f"{category.key}: filter {spec.key} names an unknown field")
        if spec.match != "equals" and spec.scope != "title":
            raise RegistryError(f"{category.key}: filter {spec.key} compares numbers of a copy")
        if (spec.upper not in title) if spec.match == "spans" else bool(spec.upper):
            raise RegistryError(f"{category.key}: filter {spec.key} has a wrong upper field")
    if category.pick is not None:
        if set(category.pick.filters) - {spec.key for spec in category.filters}:
            raise RegistryError(f"{category.key}: picking names an unknown filter")
        if category.pick.leaves_out and category.pick.leaves_out not in title:
            raise RegistryError(f"{category.key}: picking names an unknown field")
    for sort in category.sorts:
        if sort.path.removesuffix("[0]") not in title:
            raise RegistryError(f"{category.key}: sort {sort.key} names an unknown field")
        if sort.key in CORE_SORTS:
            raise RegistryError(f"{category.key}: sort {sort.key} hides a core sort")
    for lookup in category.lookups:
        provider = lookup.provider
        if lookup.scans is not None and provider is None:
            raise RegistryError(f"{category.key}: lookup {lookup.key} scans with no provider")
        if lookup.shop is not None and lookup.shop.vendor not in category.vendors:
            raise RegistryError(f"{category.key}: lookup {lookup.key} uses an unlisted service")
        if provider is None or provider.vendor is None:
            continue
        if provider.vendor not in category.vendors:
            raise RegistryError(f"{category.key}: lookup {lookup.key} uses an unlisted service")
    for account in category.accounts:
        if account.vendor not in category.vendors:
            raise RegistryError(f"{category.key}: import {account.key} uses an unlisted service")
    if category.cover_setting and (
        category.cover is None
        or category.cover_setting not in {vendor.key for vendor in category.vendors}
    ):
        raise RegistryError(f"{category.key}: cover_setting needs a cover and a listed service")
    words = [status.key for status in category.statuses]
    if len(words) != len(set(words)) or "none" in words:  # "none" asks for no status
        raise RegistryError(f'{category.key}: a status key is repeated or is "none"')
    if sum(status.unplayed for status in category.statuses) > 1:
        raise RegistryError(f"{category.key}: two statuses say that it was not played")
    importers = [spec.key for spec in category.imports]
    importers += [account.key for account in category.accounts]
    if len(importers) != len(set(importers)):
        raise RegistryError(f"{category.key}: an import key is repeated")
    if set(category.column_names) - title - copy:
        raise RegistryError(f"{category.key}: column names are given to unknown fields")
    title_columns, copy_columns = export_columns(category)
    headings = [name for _, name in (*title_columns, *copy_columns)]
    if len(headings) != len(set(headings)):
        raise RegistryError(f"{category.key}: two export columns have one name")
    if set(category.people) - title:
        raise RegistryError(f"{category.key}: people names unknown fields")
    for model in (category.title_details, category.copy_details):
        if _unbounded(model.model_json_schema()):
            raise RegistryError(f"{category.key}: a text or list has no length limit")
    for specs in (category.filters, category.sorts):
        keys = [spec.key for spec in specs]
        if len(keys) != len(set(keys)):
            raise RegistryError(f"{category.key}: a filter or sort key is repeated")


class Registry:
    def __init__(self, categories: Iterable[Category]) -> None:
        self._categories: dict[str, Category] = {}
        for category in categories:
            _check(category)
            if category.key in self._categories:
                raise RegistryError(f"Two categories have the key {category.key!r}")
            self._categories[category.key] = category

    def get(self, key: str) -> Category | None:
        return self._categories.get(key)

    def __iter__(self) -> Iterator[Category]:
        return iter(self._categories.values())

    def vendors(self) -> list[Vendor]:
        """Every outside service any category uses, once each."""
        found = {vendor.key: vendor for category in self for vendor in category.vendors}
        return list(found.values())

    def shows_pictures(self, vendor: Vendor) -> bool:
        """Whether a browser may be given this service's pictures."""
        return not vendor.pictures_only_kept or any(
            category.cover_setting == vendor.key and category.stores_covers for category in self
        )

    def image(self, vendor: Vendor | None, url: str | None) -> str | None:
        """The address of a picture, if a browser may be given it and load it."""
        if vendor is None or not self.shows_pictures(vendor):
            return None
        return image_address(vendor, url)

    def cover_words(self) -> list[str]:
        """The words BOWERSHELF_STORE_COVERS knows."""
        return sorted({category.cover_setting for category in self if category.cover_setting})

    def storing(self, words: Iterable[str]) -> "Registry":
        """This registry with covers off for each category whose word is not given."""
        given = set(words)
        return Registry(
            replace(category, covers_on=False)
            if category.cover_setting and category.cover_setting not in given
            else category
            for category in self
        )


def load_registry(modules: list[str]) -> Registry:
    return Registry(cast(Category, importlib.import_module(name).CATEGORY) for name in modules)


def get_registry(request: Request) -> Registry:
    return cast(Registry, request.app.state.registry)


RegistryDep = Annotated[Registry, Depends(get_registry)]
