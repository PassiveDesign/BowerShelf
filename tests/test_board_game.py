"""Board games: BoardGameGeek, five seconds apart, and hand entry with no key."""

import json
import logging
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.categories.board_game import CATEGORY
from bowershelf.categories.board_game.bgg import Bgg, kept, things
from bowershelf.categories.contract import FilterSpec
from bowershelf.categories.registry import Registry, RegistryError
from bowershelf.config import Settings
from bowershelf.lookups.contract import Trouble
from tests.conftest import Account, FakeClock, FakeVendors
from tests.records import add, copy
from tests.vendor_replies import bgg_errors, bgg_search, bgg_thing, bgg_things

API = "boardgamegeek.com"
KEY = "BOWERSHELF_BGG_TOKEN"
GAME = {"category": "board_game", "lookup": "bgg"}
SEARCH = "/api/v1/lookups/search"
FETCH = "/api/v1/lookups/fetch"


def body(name: str = "Tableau One", **fields: Any) -> dict[str, Any]:
    details = {"designers": ["Designer One"]}
    return {"category": "board_game", "name": name, "details": details,
            "copies": [copy()], **fields}  # fmt: skip


@pytest.fixture
def settings(tmp_path: Path, request: pytest.FixtureRequest) -> Settings:
    words = getattr(request, "param", ())
    keys = {KEY: "invented-7"}
    return Settings(config_dir=tmp_path, lookup_keys=keys, store_covers=words)


def xml(vendors: FakeVendors, path: str, content: str) -> None:
    reply = httpx2.Response(200, content=content.encode())
    vendors.register("GET", API, f"/xmlapi2/{path}", reply)


def search(client: TestClient, text: str = "tableau") -> httpx2.Response:
    return client.post(SEARCH, json={**GAME, "by": "text", "text": text})


@pytest.mark.parametrize("settings", [("bgg",)], indirect=True, ids=["stored"])
def test_a_search_and_a_fetch_at_least_5_seconds_apart(
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    clock: FakeClock,
    settings: Settings,
) -> None:
    times: list[float] = []

    def answer(content: str) -> Any:
        def reply(request: httpx2.Request) -> httpx2.Response:
            times.append(clock.now().timestamp())
            return httpx2.Response(200, content=content.encode())

        return reply

    vendors.register("GET", API, "/xmlapi2/search", answer(bgg_search(13, 13, 14)))
    vendors.register("GET", API, "/xmlapi2/thing", answer(bgg_thing(13)))
    found = search(client).json()["candidates"]
    assert [(item["ref"], item["name"], item["detail"]) for item in found] == [
        ("13", "Tableau 13", "1995"),
        ("14", "Tableau 14", "1995"),
    ]
    draft = client.post(FETCH, json={**GAME, "ref": "13"}).json()
    assert times[1] - times[0] >= 5
    assert draft["draft"] == {
        "name": "Tableau 13",
        "year": 1995,
        "barcodes": [],
        "details": {
            "designers": ["Designer One"],
            "publishers": ["Publisher One"],
            "min_players": 3,
            "max_players": 4,
            "play_time": 120,
            "min_age": 10,
            "expansion_of": "Base One",
            "bgg_id": 13,
        },
    }
    assert draft["image"] == "https://cf.geekdo-images.com/thumb.jpg"
    assert vendors.calls[0].headers["authorization"] == "Bearer invented-7"
    assert vendors.calls[0].url.params["type"] == "boardgame,boardgameexpansion"
    client.post(FETCH, json={**GAME, "ref": "13"})
    assert len(vendors.calls) == 2
    assert list((settings.config_dir / "covers").iterdir()) == []


def test_zero_and_missing_mean_not_given(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    bare = (
        '<items><item id="5"><name type="primary" value="Bare"/><minplayers value="0"/>'
        '<maxplayers value="x"/><thumbnail>https://example.test/a.jpg</thumbnail></item></items>'
    )
    xml(vendors, "thing", bare)
    reply = client.post(FETCH, json={**GAME, "ref": "5"}).json()
    assert reply["draft"]["details"] == {"bgg_id": 5}
    assert (reply["draft"]["year"], reply["image"]) == (None, None)


@pytest.mark.parametrize(
    ("content", "status", "code"),
    [
        ('<!DOCTYPE items [<!ENTITY a "b">]><items/>', 200, "lookup_failed"),
        ("<items/>", 500, "lookup_busy"),
        ("", 401, "lookup_refused"),
    ],
)
def test_a_bad_reply(
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    content: str,
    status: int,
    code: str,
) -> None:
    vendors.register("GET", API, "/xmlapi2/search", httpx2.Response(status, content=content))
    assert search(client).json()["detail"]["code"] == code


@pytest.mark.parametrize("matches", [True, False])
def test_searched_words_are_not_kept(
    matches: bool,
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    xml(vendors, "search", bgg_search(13) if matches else "<items/>")
    with caplog.at_level(logging.DEBUG, logger="bowershelf"):
        assert search(client, "zyzzyva marmalade").status_code == 200
        assert search(client, "zyzzyva  marmalade").status_code == 200
    assert len(vendors.calls) == 1
    files = [path for path in settings.config_dir.rglob("*") if path.is_file()]
    assert "bowershelf.db" in {path.name for path in files}
    for path in files:
        data = path.read_bytes().lower()
        assert b"zyzzyva" not in data and b"marmalade" not in data, path.name
    # The words are in the address BoardGameGeek is asked at. No line of ours holds them.
    ours = [record for record in caplog.records if record.name.startswith("bowershelf")]
    assert all("zyzzyva" not in record.getMessage() for record in ours)


@pytest.mark.parametrize(
    "fields",
    [
        {"details": {"artists": ["x"]}},
        {"details": {"min_players": 4, "max_players": 2}},
        {"details": {"min_players": 0}},
        {"details": {"min_age": 100}},
        {"copies": [copy(details={"sleeved": "some"})]},
        {"copies": [copy(details={"completeness": "boxed"})]},
    ],
)
def test_an_unknown_key_or_value_is_refused(
    client: TestClient, account: Account, fields: dict[str, Any]
) -> None:
    assert client.post("/api/v1/titles", json=body(**fields)).status_code == 422


def test_by_hand_with_filters_sorts_and_duplicates(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    held = copy(details={"complete": "no", "condition": "good"})
    add(client, body("Big", details={"max_players": 8, "bgg_id": 3}, copies=[held]))
    add(client, body("Small", details={"max_players": 2}))
    params = {"category": "board_game", "sort": "players"}
    listed = client.get("/api/v1/titles", params=params).json()
    assert [item["name"] for item in listed["items"]] == ["Small", "Big"]
    params = {"category": "board_game", "filter": "complete:no"}
    filtered = client.get("/api/v1/titles", params=params).json()
    assert [item["name"] for item in filtered["items"]] == ["Big"]
    data = {
        **body("Again", details={"bgg_id": 3}),
        "copies": [{"id": "33333333-3333-4333-8333-333333333333", **copy()}],
    }
    entry = {"type": "title", "id": "22222222-2222-4222-8222-222222222222", "data": data}
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    ).json()
    assert reply["results"][0]["possible_duplicates"] != [], reply
    assert vendors.calls == []


def test_several_games_are_asked_for_in_one_call_and_then_known(
    app: FastAPI, client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    access = app.state.lookups
    reply = httpx2.Response(200, text=bgg_things(1, 2, 99))
    vendors.register("GET", API, "/xmlapi2/thing", reply)
    with pytest.raises(ValueError, match="At most 20"):
        things(access, [str(number) for number in range(1, 22)])
    assert vendors.calls == []
    found = things(access, ["1", "2", "3"])
    assert sorted(found) == ["1", "2"]  # 3 did not come back, 99 was not asked for
    [call] = vendors.calls
    assert call.url.params["id"] == "1,2,3"
    assert sorted(kept(access, ["1", "2", "3", "99"])) == ["1", "2"]
    assert Bgg().fetch(access, "2", False) == found["2"]
    assert len(vendors.calls) == 1


def test_an_error_sent_with_200_is_a_problem_of_theirs(app: FastAPI, vendors: FakeVendors) -> None:
    xml(vendors, "thing", bgg_errors("Something broke"))
    access = app.state.lookups
    for ask in (lambda: things(access, ["13"]), lambda: Bgg().fetch(access, "13", False)):
        with pytest.raises(Trouble, match="BoardGameGeek had a problem"):
            ask()
    assert kept(access, ["13"]) == {}
    assert len(vendors.calls) == 2  # nothing was remembered


CASES = json.loads(
    (Path(__file__).parents[1] / "web/tests/board-game-cases.json").read_text("utf-8")
)


def listed(client: TestClient, *filters: str) -> list[str]:
    params = {"category": "board_game", "filter": list(filters)}
    reply = client.get("/api/v1/titles", params=params)
    assert reply.status_code == 200, reply.text
    return [item["name"] for item in reply.json()["items"]]


def test_players_and_time_at_their_limits(client: TestClient, account: Account) -> None:
    shaped: dict[str, str] = {}  # details -> the name of the game that has them
    for case in CASES:
        key = json.dumps(case["details"], sort_keys=True)
        if key not in shaped:
            shaped[key] = f"Tableau {len(shaped)}"
            add(client, {**body(shaped[key]), "details": case["details"]})
    for case in CASES:
        name = shaped[json.dumps(case["details"], sort_keys=True)]
        asked = f"{case['filter']}:{case['value']}"
        assert (name in listed(client, asked)) is (case["fits"] is True), case
        params = {"category": "board_game", "filter": asked}
        pickable = client.get("/api/v1/pick/titles", params=params).json()
        picked = [client.get(f"/api/v1/titles/{one}").json()["name"] for one in pickable["ids"]]
        assert (name in picked) is (case["fits"] is True), case


def test_players_and_time_with_the_other_filters(client: TestClient, account: Account) -> None:
    for name, players, minutes, complete in (
        ("Fits", 4, 45, "yes"),
        ("Too long", 4, 200, "yes"),
        ("Too few", 2, 45, "yes"),
        ("Not complete", 4, 45, "no"),
    ):
        details = {"min_players": 2, "max_players": players, "play_time": minutes}
        held = [copy(details={"complete": complete})]
        add(client, {**body(name), "details": details, "copies": held})
    assert listed(client, "players:4", "time:60", "complete:yes") == ["Fits"]


@pytest.mark.parametrize("value", ["0", "2.5", "two", "", "1234567", "-1"])
def test_a_filter_that_is_no_number_is_refused(
    value: str, client: TestClient, account: Account
) -> None:
    reply = client.get(
        "/api/v1/titles", params={"category": "board_game", "filter": f"players:{value}"}
    )
    assert reply.status_code == 422
    assert reply.json()["detail"]["code"] == "bad_filter"


@pytest.mark.parametrize(
    "spec",
    [
        FilterSpec("x", "X", "copy", "condition", "at_most"),
        FilterSpec("x", "X", "title", "min_players", "spans"),
        FilterSpec("x", "X", "title", "min_players", "spans", "nothing"),
        FilterSpec("x", "X", "title", "play_time", "at_most", "max_players"),
    ],
    ids=["a copy's", "no upper", "an unknown upper", "an upper it has no use for"],
)
def test_the_registry_checks_ranges(spec: FilterSpec) -> None:
    with pytest.raises(RegistryError):
        Registry([replace(CATEGORY, filters=(spec,))])
