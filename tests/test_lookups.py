"""The lookup routes suggest and never write."""

from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.config import Settings
from bowershelf.db import Database
from tests.conftest import Account, FakeVendors, cheap_hasher, claim, make_client
from tests.records import add, record_body
from tests.test_photos import picture, upload
from tests.vendor_replies import (
    BARCODE,
    PRIMARY,
    THUMB,
    card_id,
    card_list,
    discogs_release,
    discogs_result,
    discogs_search,
    pictures,
    scryfall_card,
)

DISCOGS = "api.discogs.com"
SCRYFALL = "api.scryfall.com"
KEY = "BOWERSHELF_DISCOGS_TOKEN"
SEARCH = "/api/v1/lookups/search"
FETCH = "/api/v1/lookups/fetch"
VINYL = {"category": "vinyl", "lookup": "discogs"}
MAGIC = {"category": "magic", "lookup": "scryfall"}
RECORDS = ("titles", "copies", "changes", "history")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={KEY: "invented-key"})


def records(settings: Settings) -> list[list[tuple[Any, ...]]]:
    with Database(settings.config_dir / "bowershelf.db").read() as connection:
        return [
            [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in RECORDS
        ]


def code(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    return str(response.json()["detail"]["code"])


def barcode_search(client: TestClient, text: str = BARCODE) -> Any:
    return client.post(SEARCH, json={**VINYL, "by": "barcode", "text": text})


def test_several_candidates_are_never_auto_picked(
    client: TestClient, account: Account, settings: Settings, vendors: FakeVendors
) -> None:
    pressings = discogs_search(discogs_result(1), discogs_result(2, country="Elsewhere"))
    vendors.json(DISCOGS, "/database/search", pressings)
    before = records(settings)
    found = barcode_search(client)
    assert found.status_code == 200, found.text
    assert [item["ref"] for item in found.json()["candidates"]] == ["1", "2"]
    assert [call.url.path for call in vendors.calls] == ["/database/search"]  # no release asked
    assert records(settings) == before


def test_fetch_gives_a_draft_and_writes_nothing(
    client: TestClient, account: Account, settings: Settings, vendors: FakeVendors
) -> None:
    vendors.json(DISCOGS, "/releases/1", discogs_release())
    before = records(settings)
    reply = client.post(FETCH, json={**VINYL, "ref": "1"})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert (body["ref"], body["link"], body["image"]) == (
        "1",
        "https://www.discogs.com/release/1",
        PRIMARY,
    )
    assert body["draft"]["name"] == "Album One"
    assert body["draft"]["barcodes"] == [BARCODE]
    assert body["draft"]["details"]["discogs_id"] == 1
    assert records(settings) == before
    client.post(FETCH, json={**VINYL, "ref": "1", "fresh": True})
    assert len(vendors.calls) == 2


def test_a_missing_key_disables_only_that_lookup(
    client: TestClient, account: Account, app: Any, vendors: FakeVendors
) -> None:
    app.state.lookups.web._keys = {}
    for reply in (barcode_search(client), client.post(FETCH, json={**VINYL, "ref": "1"})):
        assert code(reply, 409) == "lookup_not_configured"
        assert KEY in reply.json()["detail"]["message"]
    assert vendors.calls == []

    vendors.json(SCRYFALL, "/cards/search", card_list(scryfall_card()))
    cards = client.post(SEARCH, json={**MAGIC, "by": "text", "text": "card"})
    assert cards.status_code == 200 and len(cards.json()["candidates"]) == 1
    assert add(client, record_body())["name"] == "Album One"

    listed = {item["key"]: item for item in client.get("/api/v1/lookups").json()}
    assert (listed["discogs"]["configured"], listed["discogs"]["state"]) == (False, "no_key")
    assert listed["discogs"]["needs"] == [KEY]
    assert (listed["scryfall"]["configured"], listed["scryfall"]["state"]) == (True, "ok")


@pytest.mark.parametrize("status", [429, 503])
def test_busy_vendors_are_reported_and_left_alone(
    client: TestClient, account: Account, vendors: FakeVendors, status: int
) -> None:
    vendors.register("GET", DISCOGS, "/database/search", httpx2.Response(status))
    first = barcode_search(client)
    assert code(first, 503) == "lookup_busy"
    assert first.headers["retry-after"] == "30"
    assert first.json()["detail"]["message"] == "Discogs is busy. Try again in 30 seconds"
    again = client.post(SEARCH, json={**VINYL, "by": "text", "text": "album"})
    assert code(again, 503) == "lookup_busy"
    assert len(vendors.calls) == 1


@pytest.mark.parametrize(
    ("answer", "status", "name"),
    [
        (httpx2.Response(401), 502, "lookup_refused"),
        (httpx2.Response(500), 502, "lookup_failed"),
        (httpx2.Response(404), 404, "not_found"),
        (httpx2.Response(200, json={"id": 1}), 502, "lookup_failed"),
    ],
)
def test_other_vendor_trouble(
    client: TestClient,
    account: Account,
    vendors: FakeVendors,
    answer: httpx2.Response,
    status: int,
    name: str,
) -> None:
    vendors.register("GET", DISCOGS, "/releases/1", answer)
    reply = client.post(FETCH, json={**VINYL, "ref": "1"})
    assert code(reply, status) == name
    assert "invented-key" not in reply.text


@pytest.mark.parametrize(
    ("body", "name"),
    [
        ({"category": "nothing", "lookup": "discogs", "by": "text"}, "unknown_category"),
        ({"category": "vinyl", "lookup": "scryfall", "by": "text"}, "unknown_lookup"),
        ({"category": "vinyl", "lookup": "discogs", "by": "set_number"}, "bad_lookup"),
    ],
)
def test_unknown_things_are_refused(
    client: TestClient, account: Account, vendors: FakeVendors, body: Any, name: str
) -> None:
    assert code(client.post(SEARCH, json={**body, "text": "x"}), 422) == name
    assert vendors.calls == []


def test_the_text_has_limits(client: TestClient, account: Account, vendors: FakeVendors) -> None:
    for text in ("", "   ", "x" * 301):
        assert client.post(SEARCH, json={**VINYL, "by": "text", "text": text}).status_code == 422
    assert vendors.calls == []


def test_signing_in_and_the_cross_site_check_cover_the_routes(
    raw_client: TestClient, vendors: FakeVendors
) -> None:
    body = {**VINYL, "by": "text", "text": "album"}
    assert raw_client.post(SEARCH, json=body).status_code == 403
    assert raw_client.post("/api/v1/lookups/discogs/check").status_code == 403
    assert raw_client.get("/api/v1/lookups").status_code == 401
    assert vendors.calls == []


@pytest.mark.parametrize("words", [(), ("openlibrary",), ("openlibrary", "bgg")])
def test_which_services_store_covers(
    tmp_path: Path, vendors: FakeVendors, words: tuple[str, ...]
) -> None:
    settings = Settings(config_dir=tmp_path, store_covers=words)
    app = create_app(settings, hasher=cheap_hasher(), transport=vendors, background=False)
    with make_client(app) as client:
        claim(client, app)
        listed = client.get("/api/v1/lookups").json()
    found = {item["key"]: item["stores_covers"] for item in listed}
    assert found.pop("openlibrary") is ("openlibrary" in words)
    assert found.pop("bgg") is ("bgg" in words)
    assert set(found.values()) == {None}


def test_checking_a_service(client: TestClient, account: Account, vendors: FakeVendors) -> None:
    listed = client.get("/api/v1/lookups").json()
    assert {item["key"]: item["state"] for item in listed}["scryfall"] == "unused"
    assert vendors.calls == []
    vendors.json(DISCOGS, "/database/search", discogs_search())
    checked = client.post("/api/v1/lookups/discogs/check")
    assert checked.status_code == 200
    assert (checked.json()["state"], len(vendors.calls)) == ("ok", 1)
    assert "not affiliated with" in checked.json()["notice"]
    vendors.register("GET", SCRYFALL, "/cards/isd/51", httpx2.Response(500))
    assert client.post("/api/v1/lookups/scryfall/check").json()["state"] == "failed"
    assert client.post("/api/v1/lookups/nothing/check").status_code == 404


def test_no_reply_or_header_holds_the_key(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(DISCOGS, "/database/search", discogs_search(discogs_result()))
    vendors.json(DISCOGS, "/releases/1", discogs_release())
    replies = [
        barcode_search(client),
        client.post(FETCH, json={**VINYL, "ref": "1"}),
        client.get("/api/v1/lookups"),
        client.post("/api/v1/lookups/discogs/check"),
    ]
    for reply in replies:
        assert reply.status_code == 200
        assert "invented-key" not in reply.text + str(dict(reply.headers))


def live(client: TestClient, title: dict[str, Any]) -> Any:
    reply = client.get(f"/api/v1/titles/{title['id']}/live-image")
    assert reply.status_code == 200, reply.text
    return reply.json()


def test_the_live_image(client: TestClient, account: Account, vendors: FakeVendors) -> None:
    vendors.json(DISCOGS, "/releases/1", discogs_release())
    title = add(client, record_body(details={"discogs_id": 1}))
    assert live(client, title) == {"url": PRIMARY, "link": "https://www.discogs.com/release/1"}
    # No vendor id, so nothing to ask.
    assert live(client, add(client, record_body("By hand"))) is None
    assert len(vendors.calls) == 1
    # A photo of our own comes first.
    assert upload(client, title["copies"][0]["id"], picture()).status_code == 201
    assert live(client, title) is None
    assert len(vendors.calls) == 1


def test_the_live_image_gives_way_quietly(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.register("GET", DISCOGS, "/releases/1", httpx2.Response(503))
    assert live(client, add(client, record_body(details={"discogs_id": 1}))) is None
    elsewhere = discogs_release(2, images=[{"uri": "https://example.test/a.jpg"}], thumb=THUMB)
    vendors.json(DISCOGS, "/releases/2", elsewhere)
    assert client.get(f"/api/v1/titles/{card_id(9)}/live-image").status_code == 404


def test_the_live_image_of_a_card(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    vendors.json(SCRYFALL, f"/cards/{card_id(1)}", scryfall_card())
    body = record_body(
        category="magic",
        details={"set_code": "abc", "collector_number": "1", "scryfall_id": card_id(1)},
        copies=[{"owner": "shared", "details": {"finish": "foil"}}],
    )
    assert live(client, add(client, body))["url"] == pictures("front/1")["normal"]


@pytest.mark.parametrize(
    ("words", "geekdo"), [((), ""), (("bgg",), " https://cf.geekdo-images.com")]
)
def test_the_content_policy(words: tuple[str, ...], geekdo: str, tmp_path: Path) -> None:
    app = create_app(Settings(config_dir=tmp_path, store_covers=words), background=False)
    with make_client(app) as client:
        policy = client.get("/api/health").headers["content-security-policy"]
    assert policy == (
        "default-src 'self'; script-src 'self' 'wasm-unsafe-eval';"
        " img-src 'self' blob: https://*.archive.org https://archive.org"
        f" https://cards.scryfall.io{geekdo}"
        " https://covers.openlibrary.org https://i.discogs.com"
        " https://images.igdb.com;"
        " style-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self';"
        " frame-ancestors 'none'"
    )


def test_details_of_one_release(client: TestClient, account: Account, vendors: FakeVendors) -> None:
    release = discogs_release(1, identifiers=[{"type": "Matrix / Runout", "value": "INV-1"}])
    vendors.json(DISCOGS, "/releases/1", release)
    reply = client.post("/api/v1/lookups/details", json={**VINYL, "ref": "1"})
    assert reply.status_code == 200, reply.text
    assert reply.json() == {
        "ref": "1",
        "year": 1987,
        "date": "1987-05",
        "country": "Nowhere",
        "format": '2 \u00d7 Vinyl, LP, Album, 12", 33 \u2153 RPM',
        "companies": [],
        "codes": [{"text": "INV-1", "where": "", "kind": "Matrix / Runout"}],
        "notes": "",
    }
    vendors.register("GET", DISCOGS, "/releases/2", httpx2.Response(429))
    busy = client.post("/api/v1/lookups/details", json={**VINYL, "ref": "2"})
    assert busy.status_code == 503
    assert busy.json()["detail"]["code"] == "lookup_busy"
    assert busy.json()["detail"]["seconds"] == int(busy.headers["retry-after"])
