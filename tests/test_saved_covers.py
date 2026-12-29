"""Covers of books and board games, stored only when switched on."""

import logging
from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from bowershelf.app import create_app
from bowershelf.config import Settings
from tests.conftest import (
    PASSPHRASE,
    Account,
    FakeClock,
    FakeVendors,
    cheap_hasher,
    claim,
    make_client,
)
from tests.records import add, record_body
from tests.test_covers import (
    BLUE,
    RED,
    answer,
    archive,
    cover_of,
    files,
    jobs,
    jpeg,
    near,
    rows,
    served,
    step,
    vinyl,
)
from tests.vendor_replies import bgg_thing, igdb_game, ol_details

OL = "openlibrary.org"
OL_COVERS = "covers.openlibrary.org"
ARCHIVE = "archive.org"
STORAGE = "ia1.us.archive.org"
BGG = "boardgamegeek.com"
GEEKDO = "cf.geekdo-images.com"
KEY = "BOWERSHELF_BGG_TOKEN"
XML = {"Content-Type": "application/xml"}
BOTH = ("openlibrary", "bgg")


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={KEY: "invented-token"}, store_covers=BOTH)


def make_app(settings: Settings, clock: FakeClock, vendors: FakeVendors) -> FastAPI:
    return create_app(
        settings,
        clock=clock,
        hasher=cheap_hasher(),
        transport=vendors,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        background=False,
    )


def book(client: TestClient, number: int = 1, name: str = "Volume One") -> dict[str, Any]:
    details = {"open_library_id": f"OL{number}M"}
    copies = [{"owner": "shared"}]
    return add(client, record_body(name, category="book", details=details, copies=copies))


def game(client: TestClient, number: int = 13, name: str = "Tableau One") -> dict[str, Any]:
    details = {"bgg_id": number}
    copies = [{"owner": "shared"}]
    return add(client, record_body(name, category="board_game", details=details, copies=copies))


def edition(vendors: FakeVendors, **changed: Any) -> None:
    vendors.json(OL, "/api/books", ol_details(1, **changed))


def moved(to: str) -> httpx2.Response:
    return httpx2.Response(302, headers={"Location": to})


def book_picture(vendors: FakeVendors, content: bytes | None = None, number: int = 101) -> None:
    """The cover service passes the request on twice, to one of the archive's hosts."""
    vendors.register(
        "GET", OL_COVERS, f"/b/id/{number}-L.jpg", moved(f"https://{ARCHIVE}/download/a.jpg")
    )
    vendors.register("GET", ARCHIVE, "/download/a.jpg", moved(f"https://{STORAGE}/items/a.jpg"))
    vendors.register("GET", STORAGE, "/items/a.jpg", answer(content or jpeg()))


def thing(
    number: int = 13,
    image: str | None = f"https://{GEEKDO}/original.jpg",
    thumbnail: str = f"https://{GEEKDO}/thumb.jpg",
) -> str:
    xml = bgg_thing(number).replace(f"https://{GEEKDO}/thumb.jpg", thumbnail)
    if image is not None:
        xml = xml.replace("<thumbnail>", f"<image>{image}</image><thumbnail>")
    return xml


def game_pictures(
    vendors: FakeVendors, original: bytes | None = None, thumbnail: bytes | None = None
) -> None:
    vendors.register("GET", GEEKDO, "/original.jpg", answer(original or jpeg(RED)))
    vendors.register("GET", GEEKDO, "/thumb.jpg", answer(thumbnail or jpeg(BLUE)))


def described(vendors: FakeVendors, xml: str) -> None:
    vendors.register("GET", BGG, "/xmlapi2/thing", httpx2.Response(200, text=xml, headers=XML))


def hosts(vendors: FakeVendors) -> list[str]:
    return [call.url.host for call in vendors.calls]


def drain(app: FastAPI) -> None:
    while step(app):
        pass


def encoded(image: Image.Image, kind: str, **options: Any) -> bytes:
    out = BytesIO()
    image.save(out, kind, **options)
    return out.getvalue()


# --- Stored when switched on ---


def test_a_book_gets_its_large_cover(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    edition(vendors)
    book_picture(vendors)
    title = book(client)
    assert step(app)
    cover = cover_of(client, title)
    assert (cover["source"], cover["album"]) == ("openlibrary", False)
    assert near(served(client, cover), RED)
    assert hosts(vendors) == [OL, OL_COVERS, ARCHIVE, STORAGE]
    assert vendors.urls()[1] == f"https://{OL_COVERS}/b/id/101-L.jpg?default=false"
    [item] = client.get("/api/v1/titles").json()["items"]
    assert item["summary"]["cover"] == cover
    feed = client.get("/api/v1/sync").json()["changes"]
    [made] = [item for item in feed if item["type"] == "cover"]
    assert (made["data"]["source"], made["data"]["ref"]) == ("openlibrary", "OL1M")
    assert jobs(settings) == [] and len(files(settings)) == 2


@pytest.mark.parametrize("missing", ["no-number", "not-found"])
def test_a_missing_book_cover_ends_as_none(
    missing: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    edition(vendors, **({"covers": [-1]} if missing == "no-number" else {}))
    vendors.register("GET", OL_COVERS, "/b/id/101-L.jpg", httpx2.Response(404))
    title = book(client)
    assert step(app)
    assert jobs(settings) == [("none", 0)]
    assert cover_of(client, title) is None and files(settings) == []
    assert len(vendors.calls) == (1 if missing == "no-number" else 2)


def test_a_game_gets_the_original(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    described(vendors, thing())
    game_pictures(vendors)
    title = game(client)
    assert step(app)
    cover = cover_of(client, title)
    assert cover["source"] == "bgg" and near(served(client, cover), RED)
    assert [call.url.path for call in vendors.calls] == ["/xmlapi2/thing", "/original.jpg"]
    assert jobs(settings) == []


def unusable(kind: str) -> bytes:
    """Invented pictures that must not be kept."""
    if kind == "oversized":
        return b"\xff\xd8" + bytes(11 * 1024 * 1024)
    if kind == "broken":
        return b"\xff\xd8 not a picture"
    if kind == "svg":
        return b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
    if kind == "gif":
        return encoded(Image.new("RGB", (20, 20), RED), "GIF")
    return encoded(Image.new("1", (8000, 7000)), "PNG")  # too many pixels


UNUSABLE = ["oversized", "broken", "svg", "too-many-pixels"]


@pytest.mark.parametrize("kind", ["no-image", "not-found", "gif", *UNUSABLE])
def test_a_game_falls_back_to_the_thumbnail(
    kind: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    described(vendors, thing(image=None) if kind == "no-image" else thing())
    game_pictures(vendors)
    if kind == "not-found":
        vendors.register("GET", GEEKDO, "/original.jpg", httpx2.Response(404))
    elif kind != "no-image":
        vendors.register("GET", GEEKDO, "/original.jpg", answer(unusable(kind)))
    title = game(client)
    assert step(app)
    assert near(served(client, cover_of(client, title)), BLUE)
    assert jobs(settings) == []


def test_no_token_goes_to_the_image_host(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    described(vendors, thing())
    game_pictures(vendors)
    game(client)
    assert step(app)
    asked = {call.url.host: call.headers.get("authorization") for call in vendors.calls}
    assert asked == {BGG: "Bearer invented-token", GEEKDO: None}


def test_a_tall_picture_is_not_cropped(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    described(vendors, thing())
    game_pictures(vendors, encoded(Image.new("RGB", (300, 500), RED), "JPEG"))
    title = game(client)
    assert step(app)
    cover = cover_of(client, title)
    assert served(client, cover).size == (300, 500)
    small = served(client, cover, "small")
    assert abs(small.width / small.height - 0.6) < 0.01


def test_no_key_waits(tmp_path: Path, clock: FakeClock, vendors: FakeVendors) -> None:
    settings = Settings(config_dir=tmp_path, store_covers=BOTH)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        archive(vendors)
        record = vinyl(client)
        clock.advance(seconds=1)
        game(client)
        assert step(app) and vendors.calls == []
        assert step(app)  # the record is not held up
        assert cover_of(client, record) is not None
        assert jobs(settings) == [("waiting", 0)]
        clock.advance(seconds=3599)
        assert not step(app)
        clock.advance(seconds=1)
        assert step(app)
    assert jobs(settings) == [("waiting", 0)]
    assert BGG not in hosts(vendors)


# --- The setting ---


def test_an_unknown_word_is_warned_about_and_ignored(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, caplog: pytest.LogCaptureFixture
) -> None:
    settings = Settings(config_dir=tmp_path, store_covers=("bgg", "opnlibrary"))
    with caplog.at_level(logging.WARNING, "bowershelf"):
        app = make_app(settings, clock, vendors)
    stores = {category.key: category.stores_covers for category in app.state.registry}
    assert (stores["board_game"], stores["book"]) == (True, False)
    assert "BOWERSHELF_STORE_COVERS has a word that is not known" in caplog.text
    assert "Known: bgg, openlibrary" in caplog.text and "opnlibrary" not in caplog.text


@pytest.fixture
def off(tmp_path: Path, clock: FakeClock, vendors: FakeVendors) -> Iterator[TestClient]:
    settings = Settings(config_dir=tmp_path, lookup_keys={KEY: "invented-token"})
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        yield client


def test_off_is_as_before(off: TestClient, settings: Settings, vendors: FakeVendors) -> None:
    edition(vendors)
    described(vendors, thing())
    for title in (book(off), game(off)):
        assert jobs(settings) == [] and vendors.calls == []
        refused = off.post(f"/api/v1/titles/{title['id']}/cover")
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "no_cover_source"
    listed = {item["key"]: item["stores_covers"] for item in off.get("/api/v1/categories").json()}
    assert (listed["book"], listed["board_game"], listed["vinyl"]) == (False, False, True)
    title = off.get("/api/v1/titles", params={"category": "book"}).json()["items"][0]
    live = off.get(f"/api/v1/titles/{title['id']}/live-image").json()
    assert live["url"] == f"https://{OL_COVERS}/b/id/101-M.jpg"
    assert hosts(vendors) == [OL]


def test_switched_off_keeps_covers_and_stops_fetching(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, settings: Settings
) -> None:
    edition(vendors)
    book_picture(vendors)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        title = book(client)
        assert step(app)
        cover = cover_of(client, title)
        game(client)
        made = len(vendors.calls)
    off = make_app(Settings(config_dir=tmp_path), clock, vendors)
    with make_client(off) as client:
        sign_in(client)
        drain(off)
        assert jobs(settings) == []
        assert cover_of(client, title) == cover
        assert near(served(client, cover), RED)
    assert len(vendors.calls) == made


def sign_in(client: TestClient) -> None:
    reply = client.post("/api/v1/session", json={"username": "first", "password": PASSPHRASE})
    assert reply.status_code == 200, reply.text


def test_changing_the_id_while_off_removes_the_old_cover(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, settings: Settings
) -> None:
    edition(vendors)
    book_picture(vendors)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        title = book(client)
        assert step(app)
    off = make_app(Settings(config_dir=tmp_path), clock, vendors)
    with make_client(off) as client:
        sign_in(client)
        changes = {"details": {"open_library_id": "OL2M"}}
        reply = client.patch(
            f"/api/v1/titles/{title['id']}", json={"version": 1, "changes": changes}
        )
        assert reply.status_code == 200, reply.text
        assert cover_of(client, title) is None
    assert jobs(settings) == []


def test_other_services_are_not_words(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, caplog: pytest.LogCaptureFixture
) -> None:
    words = ("openlibrary", "bgg", "igdb", "upcitemdb")
    settings = Settings(config_dir=tmp_path, store_covers=words)
    with caplog.at_level(logging.WARNING, "bowershelf"):
        app = make_app(settings, clock, vendors)
    assert "is not known" in caplog.text
    with make_client(app) as client:
        claim(client, app)
        details = {"igdb_id": igdb_game()["id"]}
        body = record_body("Quest One", category="video_game", details=details)
        body["copies"] = [{"owner": "shared"}]
        title = add(client, body)
        assert not step(app)
        assert cover_of(client, title) is None
    assert jobs(settings) == [] and rows(settings, "SELECT * FROM covers") == []
    assert vendors.calls == []


# --- Pictures are untrusted ---


@pytest.mark.parametrize("service", ["openlibrary", "bgg"])
def test_a_redirect_to_a_foreign_host_is_refused(
    service: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    away = moved("https://example.test/picture.jpg")
    if service == "bgg":
        described(vendors, thing(image=None))
        vendors.register("GET", GEEKDO, "/thumb.jpg", away)
        game(client)
    else:
        edition(vendors)
        vendors.register("GET", OL_COVERS, "/b/id/101-L.jpg", away)
        book(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 1)] and files(settings) == []
    assert "example.test" not in hosts(vendors)


@pytest.mark.parametrize(
    "address",
    [
        "https://example.test/a.jpg",
        f"http://{GEEKDO}/a.jpg",
        f"https://{GEEKDO}:444/a.jpg",
        f"https://name@{GEEKDO}/a.jpg",
    ],
)
def test_an_address_on_a_foreign_host_is_never_asked_for(
    address: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    described(vendors, thing(image=address, thumbnail=address))
    game(client)
    assert step(app)
    assert jobs(settings) == [("none", 0)]
    assert hosts(vendors) == [BGG]


@pytest.mark.parametrize("kind", UNUSABLE)
@pytest.mark.parametrize("service", ["openlibrary", "bgg"])
def test_an_unusable_picture(
    service: str,
    kind: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    if service == "bgg":
        described(vendors, thing())
        game_pictures(vendors, unusable(kind), unusable(kind))
        game(client)
    else:
        edition(vendors)
        book_picture(vendors, unusable(kind))
        book(client)
    assert step(app)
    assert files(settings) == [] and rows(settings, "SELECT * FROM covers") == []
    # A game whose two pictures are both past the limits has none; anything else is tried again.
    nothing = service == "bgg" and kind == "oversized"
    assert jobs(settings) == [("none", 0) if nothing else ("waiting", 1)]


@pytest.mark.parametrize("kind", ["WEBP", "PNG"])
def test_an_animated_picture_becomes_a_still_one(
    kind: str, client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    frames = [Image.new("RGB", (60, 60), colour) for colour in (RED, BLUE)]
    moving = encoded(frames[0], kind, save_all=True, append_images=frames[1:], duration=50)
    described(vendors, thing())
    game_pictures(vendors, moving)
    title = game(client)
    assert step(app)
    stored = served(client, cover_of(client, title))
    assert near(stored, RED) and getattr(stored, "n_frames", 1) == 1
