"""Video games."""

from collections.abc import Mapping
from typing import Annotated, Any, Literal, Self

from pydantic import Field, model_validator

from bowershelf.categories.contract import (
    AccountImport,
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LibrarySpec,
    LookupSpec,
    PickSpec,
    PlaySpec,
    SortSpec,
    StatusSpec,
    Text,
    ViewSpec,
)
from bowershelf.categories.dates import PartialDate
from bowershelf.categories.video_game import steam
from bowershelf.categories.video_game.igdb import IGDB, PC, Igdb, by_steam, steam_kept
from bowershelf.categories.video_game.steam import STEAM
from bowershelf.lookups.upcitemdb import TITLES, UPCITEMDB, levels
from bowershelf.search import fold

Texts = Annotated[list[Text], Field(max_length=100)]
Completeness = Literal["loose", "boxed", "complete", "sealed"]
Condition = Literal["new", "very_good", "good", "acceptable", "poor"]
Shop = Literal["steam", "gog", "epic", "xbox", "playstation", "nintendo", "other"]
# What IGDB, and people, call the one platform.
_PC = frozenset({"pc", "windows", "microsoft windows", "pc (microsoft windows)"})


class TitleDetails(Details):
    platform: Text | None = None
    region: Text | None = None
    developer: Text | None = None
    publisher: Text | None = None
    release_date: PartialDate | None = None
    genres: Texts | None = None
    igdb_id: int | None = Field(None, gt=0)
    steam_id: int | None = Field(None, gt=0)


class CopyDetails(Details):
    completeness: Completeness | None = None
    condition: Condition | None = None
    digital: Shop | None = None  # the shop a download is from

    @model_validator(mode="after")
    def _a_download_has_no_box(self) -> Self:
        if self.digital and (self.completeness or self.condition):
            raise ValueError("A digital copy has no completeness or condition")
        return self


def _ref(details: dict[str, Any]) -> str | None:
    """With the platform, so that asking again gives that platform's date."""
    number, platform = details.get("igdb_id"), details.get("platform")
    if not isinstance(number, int):
        return None
    return f"{number}:{platform[:100]}" if platform else str(number)


def _platform(details: Mapping[str, Any]) -> str:
    platform = fold(str(details.get("platform") or "")).strip()
    return "pc" if platform in _PC else platform


def _on_pc(details: Mapping[str, Any]) -> bool:
    return _platform(details) == "pc"


def _identities(details: dict[str, Any]) -> tuple[str, ...]:
    # The same game on two platforms is two different things.
    number, platform = details.get("igdb_id"), _platform(details)
    found = [f"igdb:{number}:{platform}"] if isinstance(number, int) and platform else []
    steam = details.get("steam_id")
    if isinstance(steam, int):
        found.append(f"steam:{steam}")
    return tuple(found)


def _shop_claims(category: str) -> bool:
    # A game is often filed under consoles, so any level will do.
    return any("video game" in level for level in levels(category))


_SUMMARY = ("name", "platform", "year", "region")
_TITLE = (
    "name",
    "platform",
    "year",
    "region",
    "developer",
    "publisher",
    "release_date",
    "genres",
    "igdb_id",
    "steam_id",
    "barcodes",
)
_COPY = (
    "owner",
    "completeness",
    "condition",
    "digital",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="video_game",
    label="Video games",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=False,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(
        LookupSpec(
            "igdb",
            "IGDB",
            ("text",),
            provider=Igdb(),
            ref=_ref,
            shop=TITLES,
            shop_claims=_shop_claims,
        ),
    ),
    vendors=(IGDB, UPCITEMDB, STEAM),
    identities=_identities,
    accounts=(
        AccountImport(
            "steam",
            "Steam",
            "PC games you own there",
            STEAM,
            "Steam id, profile address or custom name",
            steam.PARTS,
            ask=steam.ask,
            join=steam.join,
            batch=200,
            cached=steam_kept,
            fetch=by_steam,
            identities=_identities,
            most=20_000,
            messages=steam.MESSAGES,
            details_vendor=IGDB,
            statement=steam.STATEMENT,
            only_with_key=True,
            library=LibrarySpec(
                source="steam",
                id_field="steam_id",
                title_details={"platform": PC},
                copy_details={"digital": "steam"},
                apart=steam.apart,
                fits=_on_pc,
                matched_field="igdb_id",
            ),
        ),
    ),
    filters=(
        FilterSpec("platform", "Platform", "title", "platform"),
        FilterSpec("region", "Region", "title", "region"),
        FilterSpec("genre", "Genre", "title", "genres"),
        FilterSpec("developer", "Developer", "title", "developer"),
        FilterSpec("completeness", "Completeness", "copy", "completeness"),
        FilterSpec("condition", "Condition", "copy", "condition"),
        FilterSpec("digital", "Digital from", "copy", "digital"),
    ),
    pick=PickSpec(("platform", "genre")),
    sorts=(
        SortSpec("platform", "Platform", "platform"),
        SortSpec("developer", "Developer", "developer"),
    ),
    people=("developer",),
    column_names={
        "igdb_id": "IGDB ID",
        "steam_id": "Steam ID",
        "digital": "Digital from",
    },
    no_place="digital",
    plays=PlaySpec("Played"),
    statuses=(
        StatusSpec("backlog", "Backlog", "Not played yet", unplayed=True),
        StatusSpec("active", "Active", "Playing now"),
        StatusSpec("shelved", "Shelved", "Paused, means to return"),
        StatusSpec("finished", "Finished", "Reached the end, or done with it"),
        StatusSpec("abandoned", "Abandoned", "Stopped, not going back"),
    ),
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
