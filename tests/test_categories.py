from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any

import pytest
from fastapi.testclient import TestClient
from pydantic import Field, ValidationError

from bowershelf.app import create_app
from bowershelf.categories import magic, vinyl
from bowershelf.categories.contract import (
    Category,
    Details,
    FilterSpec,
    SortSpec,
    StatusSpec,
    Text,
)
from bowershelf.categories.registry import MODULES, Registry, RegistryError, load_registry
from bowershelf.config import Settings
from bowershelf.lookups.contract import Vendor
from scripts.describe_categories import described
from tests.conftest import Account, FakeVendors, cheap_hasher, claim, make_client


def test_registry_loads_the_listed_modules() -> None:
    assert [category.key for category in load_registry(MODULES)] == [
        "vinyl",
        "cd",
        "book",
        "video_game",
        "board_game",
        "magic",
    ]
    assert load_registry(MODULES).get("magic").label == "MTG"  # type: ignore[union-attr]


class _LongText(Details):
    note: str | None = None


class _LongList(Details):
    notes: list[Text] | None = None


class _Inner(Details):
    note: str | None = None


class _LongInDefinitions(Details):
    rows: Annotated[list[_Inner], Field(max_length=2)] | None = None


@pytest.mark.parametrize(
    "broken",
    [
        replace(vinyl.CATEGORY, key="Vinyl"),
        replace(vinyl.CATEGORY, key="1x"),
        replace(vinyl.CATEGORY, filters=(FilterSpec("x", "X", "title", "nothing"),)),
        replace(vinyl.CATEGORY, filters=(FilterSpec("x", "X", "copy", "genres"),)),
        replace(vinyl.CATEGORY, sorts=(SortSpec("x", "X", "media_condition"),)),
        replace(vinyl.CATEGORY, sorts=(SortSpec("price", "X", "label"),)),
        replace(vinyl.CATEGORY, views=replace(vinyl.CATEGORY.views, list_fields=("nothing",))),
        replace(vinyl.CATEGORY, views=replace(vinyl.CATEGORY.views, copy_fields=("artists",))),
        replace(vinyl.CATEGORY, people=("media_condition",)),
        replace(vinyl.CATEGORY, copy_details=_LongText),
        replace(vinyl.CATEGORY, copy_details=_LongList),
        replace(magic.CATEGORY, copy_details=_LongInDefinitions, filters=()),
    ],
)
def test_registry_refuses_a_broken_category(broken: Category) -> None:
    with pytest.raises(RegistryError):
        Registry([broken])


def test_registry_refuses_duplicate_keys() -> None:
    with pytest.raises(RegistryError, match="Two categories"):
        Registry([vinyl.CATEGORY, vinyl.CATEGORY])


@pytest.mark.parametrize("number", ["149\u2605", "7d", "001"])
def test_collector_numbers_are_kept_as_typed(number: str) -> None:
    details = magic.TitleDetails.model_validate({"set_code": " ABC ", "collector_number": number})
    assert details.collector_number == number
    assert details.set_code == "abc"


@pytest.mark.parametrize(
    "details",
    [
        {"collector_number": "1"},
        {"set_code": "abc"},
        {"set_code": "abc", "collector_number": 7},
        {"set_code": "abc", "collector_number": " "},
        {"set_code": "abc", "collector_number": "1", "extra": 1},
        {"set_code": "abc", "collector_number": "1", "colours": ["X"]},
        {"set_code": "abc", "collector_number": "1", "faces": [{"power": "1"}]},
    ],
)
def test_magic_title_is_checked(details: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        magic.TitleDetails.model_validate(details)


def test_magic_copy_finish_is_required_and_language_defaults() -> None:
    assert magic.CopyDetails.model_validate({"finish": "etched"}).language == "en"
    for details in ({}, {"finish": "shiny"}, {"finish": "foil", "condition": "VG"}):
        with pytest.raises(ValidationError):
            magic.CopyDetails.model_validate(details)


def test_vinyl_grades() -> None:
    for grade in ("M", "NM", "VG+", "VG", "G+", "G", "F", "P"):
        vinyl.CopyDetails(media_condition=grade, sleeve_condition=grade)
    vinyl.CopyDetails(sleeve_condition="generic")
    for details in ({"media_condition": "generic"}, {"sleeve_condition": "LP"}):
        with pytest.raises(ValidationError):
            vinyl.CopyDetails.model_validate(details)


@pytest.mark.parametrize("value", ["1973", "1973-03", "1973-03-24", "2024-02-29"])
def test_partial_dates(value: str) -> None:
    assert vinyl.TitleDetails(release_date=value).release_date == value


@pytest.mark.parametrize("value", ["73", "1973-13", "1973-3", "1973-02-30", "March 1973"])
def test_bad_dates(value: str) -> None:
    with pytest.raises(ValidationError):
        vinyl.TitleDetails(release_date=value)


def test_vinyl_counts_and_unknown_keys() -> None:
    for details in ({"discs": 0}, {"discogs_id": 0}, {"mood": "calm"}):
        with pytest.raises(ValidationError):
            vinyl.TitleDetails.model_validate(details)


def test_endpoint_lists_both(client: TestClient, account: Account) -> None:
    listed = {item["key"]: item for item in client.get("/api/v1/categories").json()}
    assert set(listed) == {"magic", "vinyl", "cd", "book", "video_game", "board_game"}
    assert listed["magic"]["allows_stacks"] is True
    assert listed["vinyl"]["barcodes"] == "product"
    assert listed["magic"]["barcodes"] == "none"
    assert "collector_number" in listed["magic"]["title_schema"]["required"]
    assert listed["vinyl"]["copy_schema"]["additionalProperties"] is False


def test_endpoint_needs_sign_in(client: TestClient) -> None:
    assert client.get("/api/v1/categories").status_code == 401


def test_the_web_tests_see_the_current_categories() -> None:
    file = Path(__file__).parents[1] / "web" / "tests" / "categories.json"
    assert file.read_text("utf-8") == described(), "run scripts/describe_categories.py"


def test_storing_switches_a_category_off() -> None:
    service = Vendor("example", "Example", {"example.test": 1.0}, lambda web: None)
    switched = replace(
        vinyl.CATEGORY,
        key="invented",
        vendors=(*vinyl.CATEGORY.vendors, service),
        cover_setting="example",
    )
    registry = Registry([switched, vinyl.CATEGORY])
    assert registry.cover_words() == ["example"]

    def stores(words: tuple[str, ...]) -> dict[str, bool]:
        return {category.key: category.stores_covers for category in registry.storing(words)}

    assert stores(()) == {"invented": False, "vinyl": True}
    assert stores(("example", "other")) == {"invented": True, "vinyl": True}
    assert registry.storing(()).cover_words() == ["example"]
    for broken in (
        replace(switched, cover_setting="nobody"),
        replace(switched, cover=None),
    ):
        with pytest.raises(RegistryError):
            Registry([broken])


def test_which_types_are_played() -> None:
    registry = load_registry(MODULES)
    words = {c.key: None if c.plays is None else c.plays.button for c in registry}
    assert words == {
        "vinyl": "Played",
        "cd": "Played",
        "book": "Finished reading",
        "video_game": "Played",
        "board_game": "Played",
        "magic": None,
    }
    assert {c.key: [s.key for s in c.statuses] for c in registry if c.statuses} == {
        "video_game": ["backlog", "active", "shelved", "finished", "abandoned"]
    }
    game = registry.get("video_game")
    assert game is not None
    assert [s.key for s in game.statuses if s.unplayed] == ["backlog"]


@pytest.mark.parametrize(
    "keys", [("one", "one"), ("none",), ("fresh", "new")], ids=["twice", "none", "unplayed"]
)
def test_registry_refuses_bad_statuses(keys: tuple[str, ...]) -> None:
    game = load_registry(MODULES).get("video_game")
    assert game is not None
    statuses = tuple(
        StatusSpec(key, key, "Meaning", unplayed=key in ("fresh", "new")) for key in keys
    )
    with pytest.raises(RegistryError):
        Registry([replace(game, statuses=statuses)])


def test_steam_can_be_imported_from(tmp_path: Path, vendors: FakeVendors) -> None:
    for keys, configured in (({}, False), ({"BOWERSHELF_STEAM_API_KEY": "invented"}, True)):
        settings = Settings(config_dir=tmp_path / str(configured), lookup_keys=keys)
        app = create_app(settings, hasher=cheap_hasher(), transport=vendors, background=False)
        with make_client(app) as client:
            claim(client, app)
            found = client.get("/api/v1/categories").json()
        [games] = [one for one in found if one["key"] == "video_game"]
        [steam] = games["accounts"]
        assert (steam["key"], steam["library"], steam["only_with_key"]) == ("steam", True, True)
        assert steam["configured"] is configured
        assert any("not affiliated" in line for line in steam["statement"])
