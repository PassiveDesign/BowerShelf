"""Board games."""

from typing import Annotated, Any, Literal

from pydantic import Field, model_validator

from bowershelf.categories.board_game import collection
from bowershelf.categories.board_game.bgg import (
    BGG,
    MOST_IDS,
    Bgg,
    GameCover,
    kept,
    things,
)
from bowershelf.categories.contract import (
    AccountImport,
    BarcodePolicy,
    Category,
    Details,
    FilterSpec,
    LookupSpec,
    PickSpec,
    PlaySpec,
    SortSpec,
    Text,
    ViewSpec,
)
from bowershelf.lookups.contract import CoverRef
from bowershelf.lookups.upcitemdb import TITLES, UPCITEMDB, levels

Texts = Annotated[list[Text], Field(max_length=100)]
Condition = Literal["new", "very_good", "good", "acceptable", "poor"]
YesNo = Literal["yes", "no"]


class TitleDetails(Details):
    designers: Texts | None = None
    publishers: Texts | None = None
    min_players: int | None = Field(None, ge=1, le=999)
    max_players: int | None = Field(None, ge=1, le=999)
    play_time: int | None = Field(None, ge=1, le=100_000)  # minutes
    min_age: int | None = Field(None, ge=0, le=99)
    edition: Text | None = None
    expansion_of: Text | None = None
    bgg_id: int | None = Field(None, gt=0)

    @model_validator(mode="after")
    def _players(self) -> "TitleDetails":
        if self.min_players and self.max_players and self.max_players < self.min_players:
            raise ValueError("The most players cannot be fewer than the fewest")
        return self


class CopyDetails(Details):
    condition: Condition | None = None
    complete: YesNo | None = None
    sleeved: YesNo | None = None


def _ref(details: dict[str, Any]) -> str | None:
    number = details.get("bgg_id")
    return str(number) if isinstance(number, int) else None


def _cover(details: dict[str, Any]) -> CoverRef | None:
    number = _ref(details)
    return None if number is None else CoverRef(GameCover(), number)


def _identities(details: dict[str, Any]) -> tuple[str, ...]:
    number = _ref(details)
    return () if number is None else (f"bgg:{number}",)


def _shop_claims(category: str) -> bool:
    found = levels(category)
    return bool({"board games", "card games"} & set(found)) or found[:2] == [
        "toys & games",
        "games",
    ]


_SUMMARY = ("name", "designers", "year", "edition")
_TITLE = (
    "name",
    "designers",
    "year",
    "publishers",
    "min_players",
    "max_players",
    "play_time",
    "min_age",
    "edition",
    "expansion_of",
    "bgg_id",
    "barcodes",
)
_COPY = (
    "owner",
    "condition",
    "complete",
    "sleeved",
    "location_id",
    "price_cents",
    "currency",
    "purchase_date",
    "bought_from",
    "notes",
)

CATEGORY = Category(
    key="board_game",
    label="Board games",
    details_version=1,
    title_details=TitleDetails,
    copy_details=CopyDetails,
    allows_stacks=False,
    barcodes=BarcodePolicy.PRODUCT,
    lookups=(
        LookupSpec(
            "bgg",
            "BoardGameGeek",
            ("text",),
            provider=Bgg(),
            ref=_ref,
            shop=TITLES,
            shop_claims=_shop_claims,
        ),
    ),
    vendors=(BGG, UPCITEMDB),
    cover=_cover,
    cover_setting=BGG.key,
    identities=_identities,
    accounts=(
        AccountImport(
            "bgg",
            "BoardGameGeek",
            "Games you own there, with expansions",
            BGG,
            "BoardGameGeek username",
            collection.PARTS,
            ask=collection.ask,
            join=collection.join,
            batch=MOST_IDS,
            cached=kept,
            fetch=things,
            identities=_identities,
        ),
    ),
    filters=(
        FilterSpec("players", "Players", "title", "min_players", "spans", "max_players"),
        FilterSpec("time", "Time available", "title", "play_time", "at_most"),
        FilterSpec("designer", "Designer", "title", "designers"),
        FilterSpec("publisher", "Publisher", "title", "publishers"),
        FilterSpec("condition", "Condition", "copy", "condition"),
        FilterSpec("complete", "Complete", "copy", "complete"),
        FilterSpec("sleeved", "Sleeved", "copy", "sleeved"),
    ),
    pick=PickSpec(("players", "time"), leaves_out="expansion_of"),
    sorts=(
        SortSpec("designer", "Designer", "designers[0]"),
        SortSpec("play_time", "Play time", "play_time"),
        SortSpec("players", "Most players", "max_players"),
    ),
    people=("designers",),
    column_names={
        "min_players": "Fewest players",
        "max_players": "Most players",
        "play_time": "Play time (minutes)",
        "min_age": "Minimum age",
        "bgg_id": "BGG ID",
    },
    plays=PlaySpec("Played"),
    for_apps=True,
    views=ViewSpec(
        list_fields=_SUMMARY,
        detail_fields=_TITLE,
        copy_fields=_COPY,
        form_fields=_TITLE + _COPY,
    ),
)
