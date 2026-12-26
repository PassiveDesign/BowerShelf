"""What the client needs to know about each category."""

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter

from bowershelf.categories.contract import Category
from bowershelf.categories.registry import RegistryDep
from bowershelf.security.sessions import CurrentUser

router = APIRouter(prefix="/api/v1")


def _describe(category: Category) -> dict[str, Any]:
    return {
        "key": category.key,
        "label": category.label,
        "details_version": category.details_version,
        "allows_stacks": category.allows_stacks,
        "barcodes": category.barcodes,
        "lookups": [asdict(spec) for spec in category.lookups],
        "filters": [asdict(spec) for spec in category.filters],
        "sorts": [asdict(spec) for spec in category.sorts],
        "views": asdict(category.views),
        "title_schema": category.title_details.model_json_schema(),
        "copy_schema": category.copy_details.model_json_schema(),
    }


@router.get("/categories")
def categories(user: CurrentUser, registry: RegistryDep) -> list[dict[str, Any]]:
    return [_describe(category) for category in registry]
