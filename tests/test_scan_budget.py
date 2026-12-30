"""One scan, with the real categories: how many requests leave the server, and to whom."""

from collections import Counter
from itertools import permutations
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.config import Settings
from bowershelf.scan_answers import ScanAnswers
from tests.conftest import Account, FakeVendors
from tests.records import add, record_body
from tests.vendor_replies import (
    TOKEN,
    bgg_search,
    discogs_result,
    discogs_search,
    igdb_game,
    ol_edition,
)

OPEN_LIBRARY = "openlibrary.org"
DISCOGS = "api.discogs.com"
UPC = "api.upcitemdb.com"
TWITCH = "id.twitch.tv"
IGDB = "api.igdb.com"
BGG = "boardgamegeek.com"
ISBN = "9780261103573"
CODE = "4006381333931"

_KEYS = {
    "BOWERSHELF_DISCOGS_TOKEN": "invented",
    "BOWERSHELF_IGDB_CLIENT_ID": "invented",
    "BOWERSHELF_IGDB_CLIENT_SECRET": "invented",
    "BOWERSHELF_BGG_TOKEN": "invented",
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys=_KEYS)


@pytest.fixture(autouse=True)
def replies(vendors: FakeVendors) -> None:
    vendors.json(OPEN_LIBRARY, "/query.json", [ol_edition(1)])
    vendors.json(DISCOGS, "/database/search", discogs_search())
    vendors.json(UPC, "/prod/trial/lookup", {"code": "OK", "items": [{"title": "A Game"}]})


def scan(client: TestClient, vendors: FakeVendors, code: str) -> tuple[Any, dict[str, int]]:
    """The answer, and the calls by host. Any host with no reply registered fails the test."""
    vendors.calls.clear()
    reply = client.post("/api/v1/scan", json={"code": code})
    assert reply.status_code == 200, reply.text
    return reply.json(), dict(Counter(call.url.host for call in vendors.calls))


def test_in_the_collection_or_remembered_asks_nobody(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    title = add(client, record_body(barcodes=[CODE]))
    assert scan(client, vendors, CODE)[1] == {}
    client.delete(f"/api/v1/titles/{title['id']}?version=1")
    assert scan(client, vendors, CODE)[1] == {}


def test_an_isbn_asks_open_library_once(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    reply, calls = scan(client, vendors, ISBN)
    assert calls == {OPEN_LIBRARY: 1}
    assert [one["categories"] for one in reply["found"]] == [["book"]]


def test_an_isbn_nobody_knows_asks_nobody_else(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(OPEN_LIBRARY, "/query.json", [])
    assert scan(client, vendors, ISBN)[1] == {OPEN_LIBRARY: 1}


def test_a_code_discogs_knows_asks_it_once(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    found = [
        discogs_result(1),
        discogs_result(2, format=["CD"]),
        discogs_result(3, format=["DVD"]),
    ]
    vendors.json(DISCOGS, "/database/search", discogs_search(*found))
    reply, calls = scan(client, vendors, CODE)
    assert calls == {DISCOGS: 1}
    [discogs] = reply["found"]
    assert discogs["categories"] == ["vinyl", "cd"]
    assert [item["categories"] for item in discogs["candidates"]] == [["vinyl"], ["cd"], []]
    assert reply["shop"]["asked"] is False


def test_a_code_discogs_does_not_know_asks_the_shop_once(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    reply, calls = scan(client, vendors, CODE)
    assert calls == {DISCOGS: 1, UPC: 1}
    assert reply["shop"]["title"] == "A Game"
    assert [item["category"] for item in reply["by_title"]] == ["video_game", "board_game"]


@pytest.mark.parametrize(
    ("kind", "calls"),
    [
        ("Electronics > Video Game Consoles", {DISCOGS: 1, UPC: 1, TWITCH: 1, IGDB: 1}),
        ("Toys & Games > Games > Board Games", {DISCOGS: 1, UPC: 1, BGG: 1}),
        ("", {DISCOGS: 1, UPC: 1, TWITCH: 1, IGDB: 1, BGG: 1}),
    ],
    ids=["video game", "board game", "no category"],
)
def test_one_scan_with_a_shop_title_and_the_searches_the_page_then_makes(
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    kind: str,
    calls: dict[str, int],
) -> None:
    listed = {"items": [{"title": "A Game", "category": kind}]}
    vendors.json(UPC, "/prod/trial/lookup", listed)
    vendors.json(TWITCH, "/oauth2/token", TOKEN, method="POST")
    vendors.json(IGDB, "/v4/games", [igdb_game()], method="POST")
    vendors.register("GET", BGG, "/xmlapi2/search", httpx2.Response(200, text=bgg_search(13)))
    reply, asked = scan(client, vendors, CODE)
    # What the page does: the lists the shop's category names, or all of them.
    named = reply["shop"]["categories"]
    for choice in reply["by_title"]:
        if named and choice["category"] not in named:
            continue
        body = {name: choice[name] for name in ("category", "lookup")}
        searched = client.post(
            "/api/v1/lookups/search", json={**body, "by": "text", "text": reply["shop"]["title"]}
        )
        assert searched.status_code == 200, searched.text
    total = Counter(asked) + Counter(call.url.host for call in vendors.calls[sum(asked.values()) :])
    assert dict(total) == calls
    print("CALLS", kind or "no category", dict(total))


def test_a_busy_discogs_does_not_spend_the_allowance(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.register("GET", DISCOGS, "/database/search", httpx2.Response(429))
    assert scan(client, vendors, CODE)[1] == {DISCOGS: 1}
    assert scan(client, vendors, CODE)[1] == {}  # still being left alone


CD = {"title": "A Disc", "category": "Media > Music & Sound Recordings"}
GAME = {"title": "A Game", "category": "Electronics > Video Game Consoles"}


def post(client: TestClient, path: str, body: dict[str, Any]) -> Any:
    reply = client.post(f"/api/v1/{path}", json=body)
    assert reply.status_code == 200, reply.text
    return reply.json()


def from_type(client: TestClient, kind: str | None, **more: Any) -> Any:
    body = {"code": CODE, **more}
    return post(client, "scan", body if kind is None else {**body, "category": kind})


def hosts(vendors: FakeVendors) -> dict[str, int]:
    return dict(Counter(call.url.host for call in vendors.calls))


def a_game_from_its_type(client: TestClient) -> None:
    """The scan, and what the page does when the type's own name list finds nothing."""
    reply = from_type(client, "video_game")
    searches = {choice["category"]: choice for choice in reply["by_title"]}

    def search(category: str) -> None:
        body = {name: searches[category][name] for name in ("category", "lookup")}
        post(client, "lookups/search", {**body, "by": "text", "text": reply["shop"]["title"]})

    search("video_game")
    from_type(client, None, shop=False)
    search("board_game")


def test_one_code_from_home_its_own_type_and_another(
    client: TestClient,
    app: FastAPI,
    account: Account,
    vendors: FakeVendors,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vendors.json(TWITCH, "/oauth2/token", TOKEN, method="POST")
    vendors.json(IGDB, "/v4/games", [], method="POST")
    vendors.register("GET", BGG, "/xmlapi2/search", httpx2.Response(200, text=bgg_search()))
    lines = []
    orders = [
        ("a CD", CD, discogs_search(discogs_result(2, format=["CD"])), order)
        for order in permutations([None, "cd", "vinyl", "video_game"])
    ] + [
        ("a game", GAME, discogs_search(), order)
        for order in permutations([None, "video_game", "vinyl"])
    ]
    for what, listed, known, order in orders:
        vendors.json(UPC, "/prod/trial/lookup", {"code": "OK", "items": [listed]})
        vendors.json(DISCOGS, "/database/search", known)
        app.state.scan_answers = ScanAnswers(app.state.clock)
        # Discogs replies are also kept on disk: an order must not be answered by the one before.
        with app.state.database.write() as connection:
            connection.execute("DELETE FROM lookup_cache")
        vendors.calls.clear()
        for kind in order:
            if what == "a game" and kind == "video_game":
                a_game_from_its_type(client)
            else:
                from_type(client, kind)
        calls = hosts(vendors)
        calls.pop(TWITCH, None)  # a token is asked for once in a while, not once a scan
        assert calls and max(calls.values()) == 1, (what, order, calls)
        lines.append(f"CALLS {what} from {', '.join(k or 'Home' for k in order)}: {calls}")
    with capsys.disabled():
        print()
        print("\n".join(lines))


@pytest.mark.parametrize("again", [False, True])
def test_going_wider_asks_discogs_and_not_the_shop(
    client: TestClient, account: Account, vendors: FakeVendors, again: bool
) -> None:
    vendors.json(UPC, "/prod/trial/lookup", {"code": "OK", "items": [GAME]})
    vendors.calls.clear()
    from_type(client, "video_game", again=again)
    assert hosts(vendors) == {UPC: 1}
    wider = from_type(client, None, shop=False, again=again)
    assert hosts(vendors) == {UPC: 1, DISCOGS: 1}
    assert [one["lookup"] for one in wider["found"]] == ["discogs"]


def test_a_cd_scanned_from_vinyl(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(DISCOGS, "/database/search", discogs_search(discogs_result(2, format=["CD"])))
    reply = from_type(client, "vinyl")
    assert hosts(vendors) == {DISCOGS: 1}
    assert [item["categories"] for item in reply["found"][0]["candidates"]] == [["cd"]]


def test_an_isbn_scanned_from_vinyl(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(DISCOGS, "/database/search", discogs_search())
    reply = post(client, "scan", {"code": ISBN, "category": "vinyl"})
    assert hosts(vendors) == {DISCOGS: 1, OPEN_LIBRARY: 1}
    assert [one["lookup"] for one in reply["found"]] == ["discogs", "openlibrary"]


def test_a_game_scanned_from_its_type_leaves_discogs_alone(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(UPC, "/prod/trial/lookup", {"code": "OK", "items": [GAME]})
    reply = from_type(client, "video_game")
    assert hosts(vendors) == {UPC: 1}
    assert reply["shop"]["categories"] == ["video_game"] and reply["found"] == []


def test_a_code_nobody_knows_from_a_type(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(DISCOGS, "/database/search", discogs_search())
    vendors.json(UPC, "/prod/trial/lookup", {"code": "OK", "items": []})
    from_type(client, "video_game")
    assert hosts(vendors) == {DISCOGS: 1, UPC: 1}


class TestWithoutKeys:
    @pytest.fixture
    def settings(self, tmp_path: Path) -> Settings:
        return Settings(config_dir=tmp_path)

    def test_a_missing_key_asks_nobody(
        self, client: TestClient, account: Account, vendors: FakeVendors
    ) -> None:
        reply, calls = scan(client, vendors, CODE)
        assert calls == {}
        assert reply["found"][0]["problem"]["code"] == "lookup_not_configured"
