"""Without ``bgg`` in BOWERSHELF_STORE_COVERS, no BoardGameGeek picture's address leaves."""

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.categories.board_game.bgg import Bgg as Provider
from bowershelf.categories.registry import MODULES, Registry, load_registry
from bowershelf.config import Settings
from bowershelf.lookups.contract import Access, Candidate, Results
from tests.bgg_fake import Bgg, build, drain
from tests.conftest import FakeClock, FakeVendors, claim, make_client
from tests.records import EAN13, add, copy
from tests.vendor_replies import bgg_search, ol_details

PICTURE = "https://cf.geekdo-images.com/thumb.jpg"
SHOP = "api.upcitemdb.com"


def candidates(self: Provider, access: Access, by: str, text: str) -> Results:
    """A search that came with a picture, as BoardGameGeek's own may one day."""
    link = "https://boardgamegeek.com/boardgame/13"
    return Results([Candidate("13", "Tableau One", "1995", link, image=PICTURE)])


def scanning() -> Registry:
    """Board games looked up by a scanned code too, so that a scan has candidates."""
    return Registry(
        replace(category, lookups=(replace(category.lookups[0], scans=()),))
        if category.key == "board_game"
        else category
        for category in load_registry(MODULES)
    )


class Server:
    def __init__(self, folder: Path, words: tuple[str, ...], clock: FakeClock) -> None:
        self.vendors = FakeVendors()
        self.clock = clock
        keys = {"BOWERSHELF_BGG_TOKEN": "invented"}
        settings = Settings(config_dir=folder, lookup_keys=keys, store_covers=words)
        self.app: FastAPI = build(settings, clock, self.vendors, scanning())
        Bgg(self.vendors, clock)
        self.vendors.register(
            "GET",
            "boardgamegeek.com",
            "/xmlapi2/search",
            httpx2.Response(200, text=bgg_search(13)),
        )
        self.vendors.json(SHOP, "/prod/trial/lookup", {"code": "OK", "items": []})

    def replies(self, client: TestClient) -> Iterator[httpx2.Response]:
        game = add(
            client,
            {
                "category": "board_game",
                "name": "Tableau One",
                "details": {"bgg_id": 13},
                "copies": [copy()],
            },
        )
        asked = {"category": "board_game", "lookup": "bgg"}
        yield client.post("/api/v1/lookups/search", json={**asked, "by": "text", "text": "a"})
        yield client.post("/api/v1/lookups/fetch", json={**asked, "ref": "13"})
        yield client.post("/api/v1/scan", json={"code": EAN13})
        yield client.post("/api/v1/scan/shop", json={"code": EAN13})
        for path in (
            f"/titles/{game['id']}",
            f"/titles/{game['id']}/live-image",
            "/titles",
            "/sync",
            "/categories",
            "/lookups",
            "/covers",
        ):
            yield client.get(f"/api/v1{path}")
        job = str(uuid4())
        sent = {"id": job, "category": "board_game", "importer": "bgg"}
        sent |= {"account": "invented", "owner": "shared"}
        yield client.post("/api/v1/imports/jobs", json=sent)
        drain(self.app, self.clock)
        yield client.get(f"/api/v1/imports/jobs/{job}/preview")


@pytest.fixture(autouse=True)
def pictured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(Provider, "search", candidates)


def everything(folder: Path, words: tuple[str, ...], clock: FakeClock) -> dict[str, str]:
    """Every reply that could hold a picture's address: where it came from, and what it said."""
    server = Server(folder, words, clock)
    with make_client(server.app) as client:
        claim(client, server.app)
        said = {}
        for reply in server.replies(client):
            assert reply.is_success, reply.text
            said[reply.request.url.path] = reply.text + str(dict(reply.headers))
    return said


def test_off_no_reply_holds_an_address(tmp_path: Path, clock: FakeClock) -> None:
    said = everything(tmp_path, (), clock)
    assert len(said) == 13
    assert [path for path, text in said.items() if "geekdo" in text] == []


def test_on_nothing_changes(tmp_path: Path, clock: FakeClock) -> None:
    said = everything(tmp_path, ("bgg",), clock)
    holding = {path.removeprefix("/api/v1/") for path, text in said.items() if PICTURE in text}
    assert {"lookups/search", "lookups/fetch", "scan"} <= holding
    assert any(path.endswith("/live-image") for path in holding)
    assert all("https://cf.geekdo-images.com" in text for text in said.values())  # the policy


@pytest.mark.parametrize(("words", "shown"), [((), False), (("bgg",), True)])
def test_the_categories_say_whose_pictures_may_be_shown(
    words: tuple[str, ...], shown: bool, tmp_path: Path, clock: FakeClock
) -> None:
    server = Server(tmp_path, words, clock)
    with make_client(server.app) as client:
        claim(client, server.app)
        listed = client.get("/api/v1/categories").json()
    says: dict[str, Any] = {
        lookup["key"]: lookup["pictures"] for category in listed for lookup in category["lookups"]
    }
    assert says["bgg"] is shown
    assert all(value for key, value in says.items() if key != "bgg")


def test_off_the_policy_does_not_allow_it(tmp_path: Path, clock: FakeClock) -> None:
    server = Server(tmp_path, (), clock)
    with make_client(server.app) as client:
        policy = client.get("/api/health").headers["content-security-policy"]
    assert "geekdo" not in policy and "https://i.discogs.com" in policy


def test_off_the_live_image_makes_no_call(tmp_path: Path, clock: FakeClock) -> None:
    server = Server(tmp_path, (), clock)
    with make_client(server.app) as client:
        claim(client, server.app)
        body = {"category": "board_game", "name": "Tableau One", "copies": [copy()]}
        game = add(client, {**body, "details": {"bgg_id": 13}})
        assert client.get(f"/api/v1/titles/{game['id']}/live-image").json() is None
    assert server.vendors.calls == []


def test_other_services_go_on(tmp_path: Path, clock: FakeClock) -> None:
    server = Server(tmp_path, (), clock)
    server.vendors.json("openlibrary.org", "/api/books", ol_details(1))
    with make_client(server.app) as client:
        claim(client, server.app)
        body = {"category": "book", "name": "Volume One", "copies": [{"owner": "shared"}]}
        book = add(client, {**body, "details": {"open_library_id": "OL1M"}})
        live = client.get(f"/api/v1/titles/{book['id']}/live-image").json()
    assert live["url"].startswith("https://covers.openlibrary.org/")
