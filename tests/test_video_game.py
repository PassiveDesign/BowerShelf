"""Video games: IGDB, one candidate for each platform, and hand entry with no key."""

import logging
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.categories.contract import Several
from bowershelf.categories.video_game.igdb import by_steam, steam_kept
from bowershelf.config import Settings
from bowershelf.lookups.contract import Access
from bowershelf.lookups.http import Web
from tests.conftest import Account, FakeClock, FakeVendors
from tests.records import add, copy
from tests.steam_fake import Catalogue
from tests.vendor_replies import TOKEN, igdb_game

TWITCH = "id.twitch.tv"
API = "api.igdb.com"
CLIENT = "BOWERSHELF_IGDB_CLIENT_ID"
APP_KEY = "BOWERSHELF_IGDB_CLIENT_SECRET"
GAME = {"category": "video_game", "lookup": "igdb"}
SEARCH = "/api/v1/lookups/search"
FETCH = "/api/v1/lookups/fetch"


def body(name: str = "Quest One", **fields: Any) -> dict[str, Any]:
    details = {"platform": "Console One", "developer": "Studio One"}
    return {"category": "video_game", "name": name, "details": details,
            "copies": [copy()], **fields}  # fmt: skip


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={CLIENT: "invented-id", APP_KEY: "sesame-7"})


def answers(vendors: FakeVendors, *games: dict[str, Any]) -> None:
    vendors.json(TWITCH, "/oauth2/token", TOKEN, method="POST")
    vendors.json(API, "/v4/games", list(games), method="POST")


def search(client: TestClient, text: str = "quest") -> httpx2.Response:
    return client.post(SEARCH, json={**GAME, "by": "text", "text": text})


def test_one_candidate_for_each_platform(
    client: TestClient, account: Account, vendors: FakeVendors, settings: Settings
) -> None:
    answers(vendors, igdb_game())
    found = search(client, 'the "quest"; where \\ x').json()["candidates"]
    assert [(item["ref"], item["detail"]) for item in found] == [
        ("1:Console One", "Console One \u00b7 2000"),
        ("1:Console Two", "Console Two \u00b7 2002"),
    ]
    assert found[0]["image"].endswith("/t_cover_big/co1abc.jpg")
    token, query = vendors.calls
    assert "sesame" not in str(token.url) and b"client_secret=sesame-7" in token.content
    assert query.headers["authorization"] == "Bearer invented-token"
    assert query.content.startswith(b'search "the quest where x"; fields name,')
    assert list((settings.config_dir / "covers").iterdir()) == []


def test_choosing_costs_no_call_and_fills_the_platform(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    answers(vendors, igdb_game())
    search(client)
    draft = client.post(FETCH, json={**GAME, "ref": "1:Console One"}).json()["draft"]
    assert draft == {
        "name": "Quest One",
        "year": 2000,
        "barcodes": [],
        "details": {
            "platform": "Console One",
            "developer": "Studio One",
            "publisher": "Publisher One",
            "release_date": "2000-02",
            "genres": ["Puzzle"],
            "igdb_id": 1,
        },
    }
    plain = client.post(FETCH, json={**GAME, "ref": "1"}).json()["draft"]
    assert "platform" not in plain["details"] and "release_date" not in plain["details"]
    assert len(vendors.calls) == 2


def test_a_saved_game_is_refreshed_with_its_platform(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    answers(vendors, igdb_game())
    saved = body("Quest One", details={"igdb_id": 1, "platform": "Console Two"})
    add(client, {**saved, "barcodes": ["4006381333931"]})
    remembered = client.post("/api/v1/scan", json={"code": "4006381333931"}).json()["remembered"]
    assert [item["ref"] for item in remembered] == ["1:Console Two"]
    ref = remembered[0]["ref"]
    draft = client.post(FETCH, json={**GAME, "ref": ref, "fresh": True}).json()["draft"]
    assert (draft["year"], draft["details"]["release_date"][:4]) == (2002, "2002")


@pytest.mark.parametrize("platform", ["Console Three", "Typed by hand"])
def test_no_other_platforms_year_is_offered(
    platform: str, client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    consoles = [{"name": "Console One"}, {"name": "Console Three"}]
    answers(vendors, igdb_game(platforms=consoles))
    draft = client.post(FETCH, json={**GAME, "ref": f"1:{platform}"}).json()["draft"]
    assert draft["year"] is None and "release_date" not in draft["details"]


def test_the_token_is_asked_for_once_and_told_to_nobody(
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    caplog: pytest.LogCaptureFixture,
) -> None:
    answers(vendors, igdb_game())
    with caplog.at_level(logging.DEBUG):
        first = search(client, "one")
        second = search(client, "two")
    assert [call.url.host for call in vendors.calls] == [TWITCH, API, API]
    everything = first.text + second.text + caplog.text + client.get("/api/v1/lookups").text
    assert "sesame" not in everything and "invented-token" not in everything


def test_a_withdrawn_token_is_replaced_once(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.register(
        "POST",
        TWITCH,
        "/oauth2/token",
        httpx2.Response(200, json=TOKEN),
        httpx2.Response(200, json={**TOKEN, "access_token": "another"}),
    )
    vendors.register(
        "POST", API, "/v4/games", httpx2.Response(401), httpx2.Response(200, json=[igdb_game()])
    )
    assert search(client).status_code == 200
    assert vendors.calls[-1].headers["authorization"] == "Bearer another"
    assert len(vendors.calls) == 4


def test_a_bad_secret_is_refused(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.register("POST", TWITCH, "/oauth2/token", httpx2.Response(400))
    reply = search(client)
    assert reply.json()["detail"]["code"] == "lookup_refused"
    assert len(vendors.calls) == 1


def test_odd_and_missing_fields(client: TestClient, account: Account, vendors: FakeVendors) -> None:
    odd = {"id": 2, "name": "Bare", "cover": {"image_id": "../x"}, "platforms": "no",
           "first_release_date": 10**20, "release_dates": [{"y": "x"}]}  # fmt: skip
    answers(vendors, odd, {"id": 3}, {"name": "no id"})
    found = search(client).json()["candidates"]
    assert [(item["ref"], item["detail"], item["image"]) for item in found] == [("2", "", None)]
    draft = client.post(FETCH, json={**GAME, "ref": "2"}).json()["draft"]
    assert draft["details"] == {"igdb_id": 2}


def test_more_than_fifty_is_said(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    platforms = [{"name": f"Console {number}"} for number in range(60)]
    answers(vendors, igdb_game(platforms=platforms))
    reply = search(client).json()
    assert (len(reply["candidates"]), reply["more"]) == (50, True)


@pytest.mark.parametrize("matches", [True, False])
def test_searched_words_are_not_kept(
    matches: bool,
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    answers(vendors, *([igdb_game()] if matches else []))
    with caplog.at_level(logging.DEBUG):
        assert search(client, "zyzzyva marmalade").status_code == 200
        calls = len(vendors.calls)
        assert search(client, "zyzzyva  marmalade").status_code == 200
    assert len(vendors.calls) == calls
    files = [path for path in settings.config_dir.rglob("*") if path.is_file()]
    assert "bowershelf.db" in {path.name for path in files}
    for path in files:
        data = path.read_bytes().lower()
        assert b"zyzzyva" not in data and b"marmalade" not in data, path.name
    assert "zyzzyva" not in caplog.text and "marmalade" not in caplog.text


@pytest.mark.parametrize(
    "fields",
    [
        {"details": {"artists": ["x"]}},
        {"details": {"igdb_id": 0}},
        {"details": {"release_date": "2001-13"}},
        {"copies": [copy(details={"completeness": "half"})]},
        {"copies": [copy(details={"signed": "yes"})]},
    ],
)
def test_an_unknown_key_or_value_is_refused(
    client: TestClient, account: Account, fields: dict[str, Any]
) -> None:
    assert client.post("/api/v1/titles", json=body(**fields)).status_code == 422


def flagged(client: TestClient, account: Account, platform: str, number: int) -> bool:
    data = {
        **body("Again", details={"igdb_id": 9, "platform": platform}),
        "copies": [{"id": f"33333333-3333-4333-8333-33333333333{number}", **copy()}],
    }
    entry = {"type": "title", "id": f"22222222-2222-4222-8222-22222222222{number}", "data": data}
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    ).json()
    return bool(reply["results"][0]["possible_duplicates"])


def test_filters_sorts_and_duplicates_by_platform(client: TestClient, account: Account) -> None:
    add(client, body("B", details={"igdb_id": 9, "platform": "Console One"}))
    add(client, body("A", details={"platform": "Atari", "developer": "Zed"}))
    params = {"category": "video_game", "sort": "platform"}
    listed = client.get("/api/v1/titles", params=params).json()
    assert [item["name"] for item in listed["items"]] == ["A", "B"]
    params = {"category": "video_game", "filter": "platform:Atari"}
    filtered = client.get("/api/v1/titles", params=params).json()
    assert [item["name"] for item in filtered["items"]] == ["A"]
    assert not flagged(client, account, "Console Two", 1)
    assert flagged(client, account, "console one", 2)


@pytest.mark.parametrize("field", [{"completeness": "boxed"}, {"condition": "good"}])
def test_a_digital_copy_has_no_completeness_or_condition(
    client: TestClient, account: Account, field: dict[str, str]
) -> None:
    refused = client.post(
        "/api/v1/titles", json=body("A", copies=[copy(details={"digital": "gog", **field})])
    )
    assert refused.status_code == 422
    assert "no completeness or condition" in refused.text
    add(client, body("A", copies=[copy(details={"digital": "gog"})]))
    params = {"category": "video_game", "filter": "digital:gog"}
    assert client.get("/api/v1/titles", params=params).json()["total"] == 1


@pytest.mark.parametrize("platform", ["PC", "Windows", "Microsoft Windows"])
def test_the_pc_is_one_platform_by_any_name(
    client: TestClient, account: Account, platform: str
) -> None:
    add(client, body("A", details={"igdb_id": 9, "platform": "PC (Microsoft Windows)"}))
    assert flagged(client, account, platform, 9)


def test_a_steam_id_is_an_identity(client: TestClient, account: Account) -> None:
    add(client, body("A", details={"steam_id": 10}))
    data = {
        **body("Another Name", details={"steam_id": 10}),
        "copies": [{"id": "33333333-3333-4333-8333-333333333339", **copy()}],
    }
    entry = {"type": "title", "id": "22222222-2222-4222-8222-222222222229", "data": data}
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    ).json()
    assert reply["results"][0]["possible_duplicates"]


def test_a_digital_copy_is_nowhere(client: TestClient, account: Account) -> None:
    add(client, body("Download", copies=[copy(details={"digital": "steam"})]))
    add(client, body("Boxed"))
    assert client.get("/api/v1/locations/counts").json() == {"none": 1}
    found = client.get("/api/v1/copies?location_id=none").json()
    assert [item["title"]["name"] for item in found["items"]] == ["Boxed"]
    assert found["total"] == 1


def by_app(app: FastAPI, *ids: int) -> dict[str, Any]:
    return dict(by_steam(app.state.lookups, [str(one) for one in ids]))


@pytest.fixture
def catalogue(vendors: FakeVendors) -> Catalogue:
    return Catalogue(vendors)


def asked(catalogue: Catalogue, path: str) -> list[str]:
    return [question for where, question in catalogue.calls if where.endswith(f"/{path}")]


def test_games_are_found_by_steams_number_in_batches(app: FastAPI, catalogue: Catalogue) -> None:
    for number in range(1, 451):
        catalogue.knows(number)
    found = by_app(app, *range(1, 451))
    assert len(found) == 450
    assert found["7"].details["steam_id"] == 7
    assert found["7"].details["platform"] == "PC (Microsoft Windows)"
    assert found["7"].year == 2015
    assert len(asked(catalogue, "external_game_sources")) == 1
    assert len(asked(catalogue, "external_games")) == 3
    assert len(asked(catalogue, "games")) == 3


def test_200_games_in_one_reply_are_all_read(app: FastAPI, catalogue: Catalogue) -> None:
    for number in range(1, 201):
        catalogue.knows(number)
    assert len(by_app(app, *range(1, 201))) == 200


def test_a_full_reply_is_asked_again_in_halves(app: FastAPI, catalogue: Catalogue) -> None:
    for number in range(1, 201):
        catalogue.knows(number, number * 10, number * 10 + 1, number * 10 + 2)
    found = by_app(app, *range(1, 201))
    assert len(found) == 200
    assert all(isinstance(one, Several) and len(one.options) == 3 for one in found.values())
    assert len(asked(catalogue, "external_games")) == 3


def test_what_is_kept_answers_without_a_call_and_without_keys_nothing_does(
    app: FastAPI, catalogue: Catalogue, settings: Settings, tmp_path: Path, clock: FakeClock
) -> None:
    catalogue.knows(5)
    found = by_app(app, 5)
    calls = len(catalogue.calls)
    assert steam_kept(app.state.lookups, ["5", "6"]) == found
    assert len(catalogue.calls) == calls
    web = Web({}, "", clock)
    assert steam_kept(Access(web, app.state.lookups.cache), ["5"]) == {}


def test_the_main_game_wins_over_an_edition_and_an_add_on(
    app: FastAPI, catalogue: Catalogue
) -> None:
    catalogue.knows(1, 11, 12, 13)
    catalogue.games[12]["game_type"] = 1  # DLC
    catalogue.games[13]["version_parent"] = 11  # an edition
    found = by_app(app, 1)["1"]
    assert (found.ref, found.extra) == ("11", False)


def test_two_main_games_are_a_choice(app: FastAPI, catalogue: Catalogue) -> None:
    catalogue.knows(1, 11, 12)
    found = by_app(app, 1)["1"]
    assert isinstance(found, Several) and [one.ref for one in found.options] == ["11", "12"]


def test_an_id_igdb_does_not_know_is_left_out_and_an_add_on_is_said(
    app: FastAPI, catalogue: Catalogue
) -> None:
    catalogue.knows(1)
    catalogue.games[1001]["game_type"] = 2
    found = by_app(app, 1, 2)
    assert list(found) == ["1"] and found["1"].extra


def test_calls_are_a_quarter_of_a_second_apart(
    app: FastAPI, catalogue: Catalogue, clock: FakeClock
) -> None:
    for number in range(1, 1001):
        catalogue.knows(number)
    started = clock.now().timestamp()
    by_app(app, *range(1, 1001))
    calls = len(catalogue.calls)
    assert calls == 11  # the source, five of ids, five of games
    assert clock.now().timestamp() - started >= 0.25 * (calls - 1) - 0.001
