"""What a category module provides. Core code knows categories only through this."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

# Any text a person can type into a detail. Every string in a category needs a limit.
Text = Annotated[str, StringConstraints(max_length=500)]


class Details(BaseModel):
    """Base for a category's title and copy details. Unknown keys are refused."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class BarcodePolicy(StrEnum):
    PRODUCT = "product"
    NONE = "none"


@dataclass(frozen=True)
class LookupSpec:
    """Describes a lookup. Providers are not part of this version."""

    key: str
    label: str
    inputs: tuple[str, ...]


@dataclass(frozen=True)
class FilterSpec:
    key: str
    label: str
    scope: Literal["title", "copy"]
    path: str  # a field of the details model for that scope


@dataclass(frozen=True)
class SortSpec:
    key: str
    label: str
    path: str  # a field of the title details; ``name[0]`` sorts a list by its first entry


@dataclass(frozen=True)
class ViewSpec:
    list_fields: tuple[str, ...]
    detail_fields: tuple[str, ...]
    copy_fields: tuple[str, ...]
    form_fields: tuple[str, ...]


@dataclass(frozen=True)
class Category:
    key: str
    label: str
    details_version: int
    title_details: type[Details]
    copy_details: type[Details]
    allows_stacks: bool
    barcodes: BarcodePolicy
    lookups: tuple[LookupSpec, ...]
    filters: tuple[FilterSpec, ...]
    sorts: tuple[SortSpec, ...]
    views: ViewSpec
    people: tuple[str, ...] = ()  # title details that name creators, for search
