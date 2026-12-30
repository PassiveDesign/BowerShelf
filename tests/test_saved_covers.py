"""Covers of books and board games, stored only when switched on."""

import logging
import os
import sys
from collections.abc import Iterator
from datetime import UTC
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from bowershelf import bin as deleted_things
from bowershelf import covers, running
from bowershelf.__main__ import main
from bowershelf.app import create_app
from bowershelf.backups import BackupError, Backups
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
    front,
    jobs,
    jpeg,
    near,
    rows,
    served,
    step,
    vinyl,
)
from tests.test_photos import upload
from tests.vendor_replies import PRIMARY, bgg_thing, discogs_release, igdb_game, ol_details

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
    keys = {KEY: "invented-token", "BOWERSHELF_DISCOGS_TOKEN": "invented-key"}
    return Settings(config_dir=tmp_path, lookup_keys=keys, store_covers=BOTH)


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


def test_a_problem_at_boardgamegeek_is_not_no_cover(
    client: TestClient, account: Account, app: FastAPI, settings: Settings, vendors: FakeVendors
) -> None:
    described(vendors, "<errors><error><message>Something broke</message></error></errors>")
    game(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 0)]  # their trouble, so no try is used up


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


# --- A wrong cover can be removed ---


def with_cover(client: TestClient, app: FastAPI, vendors: FakeVendors) -> dict[str, Any]:
    edition(vendors)
    book_picture(vendors)
    title = book(client)
    assert step(app)
    return title


def remove(client: TestClient, title: dict[str, Any]) -> None:
    cover = cover_of(client, title)
    assert client.delete(f"/api/v1/covers/{cover['id']}").status_code == 204
    assert cover_of(client, title) is None
    assert client.get(f"/api/v1/covers/{cover['id']}").status_code == 404
    assert client.delete(f"/api/v1/covers/{cover['id']}").status_code == 404


def test_a_removed_cover_stays_removed(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, settings: Settings
) -> None:
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        title = with_cover(client, app, vendors)
        remove(client, title)
        made = len(vendors.calls)
        path = f"/api/v1/titles/{title['id']}"
        renamed = client.patch(path, json={"version": 1, "changes": {"name": "Other"}})
        assert renamed.status_code == 200
        assert not step(app)
    for words in (BOTH, (), BOTH):
        app = make_app(
            Settings(config_dir=tmp_path, store_covers=words, lookup_keys=settings.lookup_keys),
            clock,
            vendors,
        )
        with make_client(app) as client:
            sign_in(client)
            assert not step(app)
            assert cover_of(client, title) is None and jobs(settings) == []
    with make_client(app) as client:
        sign_in(client)
        gone = client.delete(f"{path}?version=2")
        deletion = gone.headers["X-BowerShelf-Deletion-Id"]
        assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
        assert jobs(settings) == [] and not step(app)
    assert len(vendors.calls) == made


def test_asking_brings_it_back(
    client: TestClient, account: Account, app: FastAPI, settings: Settings, vendors: FakeVendors
) -> None:
    title = with_cover(client, app, vendors)
    remove(client, title)
    assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
    assert step(app)
    assert cover_of(client, title) is not None
    assert rows(settings, "SELECT * FROM cover_refusals") == []


def test_another_id_ends_the_refusal(
    client: TestClient, account: Account, app: FastAPI, settings: Settings, vendors: FakeVendors
) -> None:
    title = with_cover(client, app, vendors)
    remove(client, title)
    changes = {"details": {"open_library_id": "OL2M"}}
    path = f"/api/v1/titles/{title['id']}"
    assert client.patch(path, json={"version": 1, "changes": changes}).status_code == 200
    assert jobs(settings) == [("waiting", 0)]
    assert rows(settings, "SELECT * FROM cover_refusals") == []


def test_removing_while_its_picture_is_on_the_way(
    client: TestClient, account: Account, app: FastAPI, settings: Settings, vendors: FakeVendors
) -> None:
    archive(vendors)
    title = vinyl(client)
    assert step(app)
    path = f"/api/v1/titles/{title['id']}/cover"
    assert client.post(path).status_code == 202

    def remove_meanwhile(request: httpx2.Request) -> httpx2.Response:
        remove(client, title)
        return answer(jpeg())

    vendors.register("GET", "coverartarchive.org", front(1), remove_meanwhile)
    assert step(app)
    assert cover_of(client, title) is None and jobs(settings) == []
    assert rows(settings, "SELECT source FROM cover_refusals") == [("coverartarchive",)]
    assert len(files(settings)) == 2  # the removed one waits for the purge


def test_the_live_picture_of_a_removed_cover_is_not_shown(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    title = with_cover(client, app, vendors)
    remove(client, title)
    made = len(vendors.calls)
    assert client.get(f"/api/v1/titles/{title['id']}/live-image").json() is None
    assert len(vendors.calls) == made
    # A record's live picture is another service's, so it is still shown.
    archive(vendors)
    vendors.json("api.discogs.com", "/releases/1", discogs_release())
    record = vinyl(client)
    assert step(app)
    remove(client, record)
    live = client.get(f"/api/v1/titles/{record['id']}/live-image")
    assert live.json()["url"] == PRIMARY


def test_a_chosen_photo_wins_over_a_saved_cover(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    title = with_cover(client, app, vendors)
    photo = upload(client, title["copies"][0]["id"], jpeg(BLUE)).json()["id"]
    path = f"/api/v1/titles/{title['id']}"
    assert (
        client.patch(path, json={"version": 1, "changes": {"cover_photo_id": photo}}).status_code
        == 200
    )
    assert cover_of(client, title) == {"type": "photo", "id": photo}


def test_purge_forgets_refusals(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    title = with_cover(client, app, vendors)
    remove(client, title)
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    clock.advance(days=31)
    deleted_things.purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    assert rows(settings, "SELECT * FROM cover_refusals") == []
    assert rows(settings, "SELECT * FROM titles") == []


# --- All of one service at once ---


def backed_up(settings: Settings, clock: FakeClock) -> None:
    backups = Backups(settings.config_dir, clock, UTC, "UTC")
    clock.advance(seconds=1)
    backups.take("asked")


def test_remove_covers_command(
    tmp_path: Path,
    clock: FakeClock,
    vendors: FakeVendors,
    settings: Settings,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        title = with_cover(client, app, vendors)
        described(vendors, thing())
        game_pictures(vendors)
        played = game(client)
        assert step(app)
        kept = cover_of(client, played)
        cover = cover_of(client, title)
    held = running.hold(tmp_path)
    with pytest.raises(covers.NotNow, match="Stop it first"):
        covers.remove_all(tmp_path, "openlibrary", clock)
    os.close(held)
    assert len(files(settings)) == 4

    command = ["bowershelf", "--config-dir", str(tmp_path), "remove-covers", "openlibrary"]
    monkeypatch.setattr(sys, "argv", command)
    main()
    assert capsys.readouterr().out == "Removed 1 cover\n"
    assert len(files(settings)) == 2
    backed_up(settings, clock)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        sign_in(client)
        assert cover_of(client, title) is None and cover_of(client, played) == kept
        feed = client.get("/api/v1/sync").json()["changes"]
        assert [item["op"] for item in feed if item["id"] == cover["id"]][-1] == "delete"


@pytest.mark.parametrize("still_on", [True, False], ids=["on", "off"])
@pytest.mark.parametrize("kind", ["book", "game"])
def test_a_title_restored_after_remove_covers_has_no_broken_cover(
    kind: str,
    still_on: bool,
    tmp_path: Path,
    clock: FakeClock,
    vendors: FakeVendors,
    settings: Settings,
) -> None:
    word = "openlibrary" if kind == "book" else "bgg"
    edition(vendors)
    book_picture(vendors)
    described(vendors, thing())
    game_pictures(vendors)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        title = book(client) if kind == "book" else game(client)
        assert step(app)
        old = cover_of(client, title)
        gone = client.delete(f"/api/v1/titles/{title['id']}?version=1")
        deletion = gone.headers["X-BowerShelf-Deletion-Id"]
    assert covers.remove_all(tmp_path, word, clock) == 0
    assert files(settings) == []
    words = BOTH if still_on else ()
    later = Settings(config_dir=tmp_path, store_covers=words, lookup_keys=settings.lookup_keys)
    app = make_app(later, clock, vendors)
    with make_client(app) as client:
        sign_in(client)
        reply = client.post(f"/api/v1/bin/{deletion}/restore")
        assert reply.status_code == 200, reply.text
        assert "cover" not in [item["type"] for item in reply.json()["restored"]]
        assert rows(settings, "SELECT * FROM covers WHERE deleted_at IS NULL") == []
        assert cover_of(client, title) is None
        assert jobs(settings) == ([("waiting", 0)] if still_on else [])
        backed_up(settings, clock)
        if still_on:
            assert step(app)
            assert cover_of(client, title)["id"] != old["id"]
            backed_up(settings, clock)


def test_remove_covers_leaves_other_groups_alone(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, settings: Settings
) -> None:
    archive(vendors)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        record = vinyl(client)
        assert step(app)
        cover = cover_of(client, record)
        gone = client.delete(f"/api/v1/titles/{record['id']}?version=1")
    assert covers.remove_all(tmp_path, "bgg", clock) == 0
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        sign_in(client)
        deletion = gone.headers["X-BowerShelf-Deletion-Id"]
        assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
        assert cover_of(client, record) == cover
        assert near(served(client, cover), RED)


@pytest.mark.parametrize("action", ["look-again", "remove"])
@pytest.mark.parametrize("kind", ["record", "book", "game"])
def test_following_the_advice_works(
    kind: str,
    action: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    edition(vendors)
    book_picture(vendors)
    described(vendors, thing())
    game_pictures(vendors)
    archive(vendors)
    title = {"record": vinyl, "book": book, "game": game}[kind](client)
    assert step(app)
    cover = cover_of(client, title)
    app.state.covers.files.path(cover["id"], "small").unlink()
    with pytest.raises(BackupError, match="choose Look for the cover again or Remove this cover"):
        backed_up(settings, clock)
    if action == "remove":
        assert client.delete(f"/api/v1/covers/{cover['id']}").status_code == 204
    else:
        assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
        assert step(app)
    backed_up(settings, clock)


@pytest.mark.parametrize("kind", ["record", "book", "game"])
def test_following_the_advice_works_with_covers_off(
    kind: str, tmp_path: Path, clock: FakeClock, vendors: FakeVendors, settings: Settings
) -> None:
    edition(vendors)
    book_picture(vendors)
    described(vendors, thing())
    game_pictures(vendors)
    archive(vendors)
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        claim(client, app)
        title = {"record": vinyl, "book": book, "game": game}[kind](client)
        assert step(app)
        cover = cover_of(client, title)
    app = make_app(Settings(config_dir=tmp_path), clock, vendors)
    app.state.covers.files.path(cover["id"], "small").unlink()
    with make_client(app) as client:
        sign_in(client)
        with pytest.raises(BackupError, match="clear its Discogs"):
            backed_up(settings, clock)
        # The other way the message gives: clear the ID.
        number = {"record": "discogs_id", "book": "open_library_id", "game": "bgg_id"}[kind]
        changes = {"details": {number: None}}
        reply = client.patch(
            f"/api/v1/titles/{title['id']}", json={"version": 1, "changes": changes}
        )
        assert reply.status_code == 200, reply.text
        backed_up(settings, clock)
