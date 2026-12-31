"""Video games: IGDB, one candidate for each platform, and hand entry with no key."""

import logging
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from bowershelf.config import Settings
from tests.conftest import Account, FakeVendors
from tests.records import add, copy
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
