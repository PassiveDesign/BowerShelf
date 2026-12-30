"""Covers: fetched by a queue, kept on disk, and never a Discogs picture."""

import asyncio
import threading
from io import BytesIO
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from bowershelf import bin as deleted_things
from bowershelf.app import create_app
from bowershelf.config import Settings
from bowershelf.db import Database
from bowershelf.lookups.contract import Failed
from bowershelf.lookups.discogs import DISCOGS
from tests.conftest import Account, FakeClock, FakeVendors, cheap_hasher, claim, make_client
from tests.records import add, record_body
from tests.test_photos import upload
from tests.vendor_replies import (
    PRIMARY,
    card_id,
    discogs_release,
    discogs_result,
    discogs_search,
    linked_groups,
    linked_releases,
    mbid,
    release_in_group,
    scryfall_card,
    two_sided_card,
)

API = "api.discogs.com"
SCRYFALL = "api.scryfall.com"
PICTURES = "cards.scryfall.io"
MB = "musicbrainz.org"
CAA = "coverartarchive.org"
KEY = "BOWERSHELF_DISCOGS_TOKEN"
RED = (200, 20, 20)
BLUE = (20, 20, 200)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={KEY: "invented-key"})


def jpeg(colour: tuple[int, int, int] = RED, kind: str = "JPEG") -> bytes:
    out = BytesIO()
    Image.new("RGB", (500, 500), colour).save(out, kind)
    return out.getvalue()


def answer(content: bytes) -> httpx2.Response:
    return httpx2.Response(200, content=content)


def front(number: int) -> str:
    return f"/release/{mbid(number)}/front-500"


def archive(vendors: FakeVendors, content: bytes | None = None) -> None:
    """One linked release with a front."""
    vendors.json(MB, "/ws/2/url", linked_releases(1))
    vendors.register("GET", CAA, front(1), answer(content or jpeg()))


GROUP = 90  # an invented release group of the linked release
MASTERS = 91  # and one that only the Discogs master leads to


def group_front(number: int) -> str:
    return f"/release-group/{mbid(number)}/front-500"


def album_cover(vendors: FakeVendors) -> None:
    """One linked release without a front, whose release group has one."""
    vendors.json(MB, "/ws/2/url", linked_releases(2))
    vendors.register("GET", CAA, front(2), httpx2.Response(404))
    vendors.json(MB, f"/ws/2/release/{mbid(2)}", release_in_group(2, GROUP))
    vendors.register("GET", CAA, group_front(GROUP), answer(jpeg(BLUE)))


def musicbrainz(vendors: FakeVendors, releases: tuple[int, ...] = (), masters: int = 0) -> None:
    """What MusicBrainz says about a Discogs release page and a master page."""

    def about(request: httpx2.Request) -> httpx2.Response:
        if "/master/" in request.url.params["resource"]:
            groups = linked_groups(*([MASTERS] if masters else []))
            return httpx2.Response(200, json=groups)
        if not releases:
            return httpx2.Response(404)
        return httpx2.Response(200, json=linked_releases(*releases))

    vendors.register("GET", MB, "/ws/2/url", about)


def route(vendors: FakeVendors, case: str) -> None:
    """Invented answers that lead to a cover by one route, or to none."""
    linked = () if case.startswith(("master", "nothing")) else (1,)
    musicbrainz(vendors, linked, masters=1)
    master = {} if case == "nothing" else {"master_id": 7}
    vendors.json(API, "/releases/1", discogs_release(**master))
    missing = httpx2.Response(404)
    vendors.register("GET", CAA, front(1), answer(jpeg()) if case == "exact" else missing)
    vendors.json(MB, f"/ws/2/release/{mbid(1)}", release_in_group(1, GROUP))
    vendors.register(
        "GET", CAA, group_front(GROUP), answer(jpeg(BLUE)) if case == "group" else missing
    )
    vendors.register("GET", CAA, group_front(MASTERS), answer(jpeg(BLUE)))


def vinyl(client: TestClient, number: int = 1, name: str = "Album One") -> dict[str, Any]:
    return add(client, record_body(name, details={"discogs_id": number}))


def card(client: TestClient, number: int) -> dict[str, Any]:
    details = {"set_code": "abc", "collector_number": str(number), "scryfall_id": card_id(number)}
    copies = [{"owner": "shared", "details": {"finish": "foil"}}]
    return add(client, record_body(category="magic", details=details, copies=copies))


def step(app: FastAPI) -> bool:
    done: bool = app.state.covers.step()
    return done


def cover_of(client: TestClient, title: dict[str, Any]) -> Any:
    return client.get(f"/api/v1/titles/{title['id']}").json()["cover"]


def rows(settings: Settings, sql: str) -> list[tuple[Any, ...]]:
    with Database(settings.config_dir / "bowershelf.db").read() as connection:
        return [tuple(row) for row in connection.execute(sql)]


def jobs(settings: Settings) -> list[tuple[Any, ...]]:
    return rows(settings, "SELECT state, attempts FROM cover_jobs ORDER BY rowid")


def files(settings: Settings, folder: str = "covers") -> list[str]:
    root = settings.config_dir / folder
    return sorted(path.name for path in root.rglob("*") if path.is_file())


def served(client: TestClient, cover: dict[str, Any], size: str = "large") -> Image.Image:
    assert cover["type"] == "cover"
    reply = client.get(f"/api/v1/covers/{cover['id']}", params={"size": size})
    assert reply.status_code == 200, reply.text
    assert reply.headers["content-type"] == "image/jpeg"
    assert reply.headers["cache-control"] == "private, max-age=31536000, immutable"
    return Image.open(BytesIO(reply.content)).convert("RGB")


def near(image: Image.Image, colour: tuple[int, int, int]) -> bool:
    pixel = image.getpixel((image.width // 2, image.height // 2))
    assert isinstance(pixel, tuple)
    return all(abs(a - b) < 20 for a, b in zip(pixel, colour, strict=True))


def test_no_discogs_image_is_written_to_disk(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    vendors.json(API, "/database/search", discogs_search(discogs_result()))
    vendors.json(API, "/releases/1", discogs_release())
    vendors.json(MB, "/ws/2/url", linked_releases())
    asked = {"category": "vinyl", "lookup": "discogs"}
    search = client.post("/api/v1/lookups/search", json={**asked, "by": "text", "text": "x"})
    assert search.status_code == 200
    draft = client.post("/api/v1/lookups/fetch", json={**asked, "ref": "1"}).json()
    title = add(client, {**record_body(), **draft["draft"]})
    live = client.get(f"/api/v1/titles/{title['id']}/live-image").json()
    assert live["url"] == PRIMARY
    while step(app):
        pass
    assert jobs(settings) == [("none", 0)]
    assert cover_of(client, title) is None
    assert not [call for call in vendors.calls if call.url.host == "i.discogs.com"]
    assert files(settings) == files(settings, "photos") == []
    for vendor in app.state.registry.vendors():
        with pytest.raises(Failed):
            app.state.lookups.web.get_image(vendor, PRIMARY)
    with pytest.raises(Failed):
        app.state.lookups.web.get_image(DISCOGS, PRIMARY)


def test_a_two_sided_card_gets_its_image(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    vendors.json(SCRYFALL, f"/cards/{card_id(2)}", two_sided_card())
    vendors.register("GET", PICTURES, "/normal/front/2.jpg", answer(jpeg(BLUE)))
    title = card(client, 2)
    assert step(app)
    assert near(served(client, cover_of(client, title)), BLUE)
    assert [call.url.path for call in vendors.calls][-1] == "/normal/front/2.jpg"


def test_the_archive_path_and_its_redirect(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    vendors.json(MB, "/ws/2/url", linked_releases(1, 2))
    vendors.register("GET", CAA, front(1), httpx2.Response(404))
    away = "http://ia1.us.archive.org/items/front.jpg"
    vendors.register("GET", CAA, front(2), httpx2.Response(307, headers={"Location": away}))
    vendors.register("GET", "ia1.us.archive.org", "/items/front.jpg", answer(jpeg()))
    title = vinyl(client)
    assert cover_of(client, title) is None
    assert step(app)
    cover = cover_of(client, title)
    assert near(served(client, cover), RED)
    assert served(client, cover, "small").width == 400
    assert jobs(settings) == [] and len(files(settings)) == 2
    assert dict(vendors.calls[0].url.params) == {
        "resource": "https://www.discogs.com/release/1",
        "inc": "release-rels",
        "fmt": "json",
    }
    assert vendors.urls()[-1] == "https://ia1.us.archive.org/items/front.jpg"
    assert not step(app)


def test_busy_is_waited_for_and_not_counted(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    vendors.register(
        "GET",
        MB,
        "/ws/2/url",
        httpx2.Response(503),
        lambda request: httpx2.Response(200, json=linked_releases(1)),
    )
    vendors.register("GET", CAA, front(1), answer(jpeg()))
    title = vinyl(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 0)]
    assert not step(app)
    clock.advance(seconds=30)
    assert step(app)
    assert cover_of(client, title)["type"] == "cover"


def test_it_gives_up_after_the_seventh_failure(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    vendors.json(MB, "/ws/2/url", linked_releases(1))
    vendors.register("GET", CAA, front(1), answer(b"not a picture"))
    vinyl(client)
    for attempt, minutes in enumerate((1, 5, 30, 120, 360, 360), start=1):
        assert step(app)
        assert jobs(settings) == [("waiting", attempt)]
        clock.advance(minutes=minutes, seconds=-1)
        assert not step(app)
        clock.advance(seconds=1)
    assert step(app)
    assert jobs(settings) == [("failed", 7)]
    clock.advance(days=30)
    assert not step(app)
    assert files(settings) == []


def test_an_unexpected_error_counts_and_is_logged(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    archive(vendors)

    def full(cover_id: str, processed: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(app.state.covers.files, "write", full)
    title = vinyl(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 1)]
    assert cover_of(client, title) is None
    assert "A cover could not be stored" in caplog.text


def test_an_outage_between_faults_does_not_count(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    def down(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("unreachable", request=request)

    vendors.json(MB, "/ws/2/url", linked_releases(1))
    vendors.register("GET", CAA, front(1), answer(b"not a picture"), down, answer(b"nor this"))
    vinyl(client)
    for expected in (1, 1, 2):
        assert step(app)
        assert jobs(settings) == [("waiting", expected)]
        clock.advance(minutes=6)


def test_newest_first(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    vendors: FakeVendors,
) -> None:
    archive(vendors)
    older = vinyl(client, 1, "Older")
    clock.advance(seconds=1)
    newer = vinyl(client, 2, "Newer")
    assert step(app)
    assert cover_of(client, older) is None and cover_of(client, newer) is not None


def test_an_edited_id_replaces_the_cover_and_the_title_keeps_its_version(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    archive(vendors)
    title = vinyl(client)
    path = f"/api/v1/titles/{title['id']}"
    assert step(app)
    first = cover_of(client, title)
    assert client.get(path).json()["version"] == 1

    renamed = client.patch(path, json={"version": 1, "changes": {"name": "Other"}})
    assert renamed.status_code == 200 and jobs(settings) == []

    moved = client.patch(path, json={"version": 2, "changes": {"details": {"discogs_id": 2}}})
    assert moved.status_code == 200, moved.text
    assert cover_of(client, title) is None
    assert jobs(settings) == [("waiting", 0)]
    assert client.get(f"/api/v1/covers/{first['id']}").status_code == 404
    assert client.get("/api/v1/bin").json()["total"] == 0
    [deletion] = rows(settings, "SELECT deletion_id FROM covers WHERE deleted_at IS NOT NULL")
    assert client.post(f"/api/v1/bin/{deletion[0]}/restore").status_code == 404

    assert step(app)
    assert cover_of(client, title)["id"] != first["id"]
    cleared = client.patch(path, json={"version": 3, "changes": {"details": {"discogs_id": None}}})
    assert cleared.status_code == 200
    assert cover_of(client, title) is None and jobs(settings) == []


def test_a_title_deleted_while_its_picture_was_on_the_way(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    title = vinyl(client)

    def delete_meanwhile(request: httpx2.Request) -> httpx2.Response:
        assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
        return answer(jpeg())

    vendors.json(MB, "/ws/2/url", linked_releases(1))
    vendors.register("GET", CAA, front(1), delete_meanwhile)
    assert step(app)
    assert jobs(settings) == [] and files(settings) == []
    assert rows(settings, "SELECT * FROM covers") == []


def test_which_cover_shows(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    archive(vendors)
    title = vinyl(client)
    path = f"/api/v1/titles/{title['id']}"
    photo = upload(client, title["copies"][0]["id"], jpeg(BLUE)).json()["id"]
    assert cover_of(client, title) == {"type": "photo", "id": photo}
    assert step(app)
    assert cover_of(client, title)["type"] == "cover"
    chosen = client.patch(path, json={"version": 1, "changes": {"cover_photo_id": photo}})
    assert chosen.status_code == 200
    assert cover_of(client, title) == {"type": "photo", "id": photo}
    [item] = client.get("/api/v1/titles").json()["items"]
    assert item["summary"]["cover"] == {"type": "photo", "id": photo}


def test_the_feed_the_bin_and_the_purge(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    archive(vendors)
    title = vinyl(client)
    assert step(app)
    cover = cover_of(client, title)
    feed = client.get("/api/v1/sync").json()["changes"]
    [made] = [item for item in feed if item["type"] == "cover"]
    assert (made["id"], made["op"], made["data"]["title_id"], made["data"]["source"]) == (
        cover["id"],
        "upsert",
        title["id"],
        "coverartarchive",
    )

    gone = client.delete(f"/api/v1/titles/{title['id']}?version=1")
    assert client.get(f"/api/v1/covers/{cover['id']}").status_code == 404
    [item] = client.get("/api/v1/bin").json()["items"]
    assert (item["type"], item["detail"]) == ("title", "1 copy")
    deletion = gone.headers["X-BowerShelf-Deletion-Id"]
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert cover_of(client, title) == cover and jobs(settings) == []
    assert near(served(client, cover), RED)

    assert client.delete(f"/api/v1/titles/{title['id']}?version=3").status_code == 204
    clock.advance(days=31)
    deleted_things.purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    assert rows(settings, "SELECT * FROM covers") == [] and files(settings) == []


def test_a_job_cut_short_by_a_delete_is_queued_again_on_restore(
    client: TestClient, account: Account, settings: Settings
) -> None:
    title = vinyl(client)
    gone = client.delete(f"/api/v1/titles/{title['id']}?version=1")
    assert jobs(settings) == []
    deletion = gone.headers["X-BowerShelf-Deletion-Id"]
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert jobs(settings) == [("waiting", 0)]


def test_looking_for_a_cover_again(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    vendors.json(MB, "/ws/2/url", linked_releases())
    vendors.json(API, "/releases/1", discogs_release())
    title = vinyl(client)
    assert step(app) and jobs(settings) == [("none", 0)]
    again = client.post(f"/api/v1/titles/{title['id']}/cover")
    assert again.status_code == 202
    assert jobs(settings) == [("waiting", 0)]

    hand = add(client, record_body("By hand"))
    refused = client.post(f"/api/v1/titles/{hand['id']}/cover")
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "no_cover_source"


def test_a_webp_cover_is_accepted_while_a_webp_upload_is_not(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    pictures = {"grid": "https://cards.scryfall.io/grid/front/1.webp"}
    vendors.json(SCRYFALL, f"/cards/{card_id(1)}", scryfall_card(image_uris=pictures))
    vendors.register("GET", PICTURES, "/grid/front/1.webp", answer(jpeg(RED, "WEBP")))
    title = card(client, 1)
    assert step(app)
    assert near(served(client, cover_of(client, title)), RED)
    refused = upload(client, title["copies"][0]["id"], jpeg(RED, "WEBP"))
    assert refused.status_code == 415


def test_the_worker_runs_by_itself(tmp_path: Path, vendors: FakeVendors) -> None:
    archive(vendors)
    settings = Settings(config_dir=tmp_path)
    app = create_app(settings, hasher=cheap_hasher(), transport=vendors, sleep=lambda s: None)
    done = threading.Event()
    step = app.state.covers.step

    def watched() -> bool:
        worked: bool = step()
        if not worked and not jobs(settings) and rows(settings, "SELECT * FROM covers"):
            done.set()
        return worked

    app.state.covers.step = watched
    with make_client(app) as client:
        claim(client, app)
        title = vinyl(client)

        async def wait() -> bool:
            return await asyncio.to_thread(done.wait, 20)

        assert asyncio.run(wait())
        assert cover_of(client, title)["type"] == "cover"
    assert app.state.lookups.web.closed


# --- The album's cover when the pressing has none ---


@pytest.mark.parametrize(
    "case",
    ["group", "master", "group, then master"],
    ids=["release-group", "nothing-linked", "group-without-front"],
)
def test_the_album_routes(
    case: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    route(vendors, case)
    title = vinyl(client)
    assert step(app)
    cover = cover_of(client, title)
    assert (cover["source"], cover["album"]) == ("coverartarchive", True)
    assert near(served(client, cover), BLUE)
    used = group_front(GROUP if case == "group" else MASTERS)
    assert vendors.calls[-1].url.path == used
    assert jobs(settings) == []


def test_none_of_the_routes_ends_as_none(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    route(vendors, "group, then master")
    vendors.register("GET", CAA, group_front(MASTERS), httpx2.Response(404))
    title = vinyl(client)
    assert step(app)
    assert jobs(settings) == [("none", 0)]
    assert cover_of(client, title) is None and files(settings) == []


@pytest.mark.parametrize(
    ("case", "calls"),
    [("exact", 2), ("group", 4), ("master", 4), ("group, then master", 7), ("nothing", 2)],
)
def test_calls_for_each_route(
    case: str,
    calls: int,
    client: TestClient,
    account: Account,
    app: FastAPI,
    vendors: FakeVendors,
) -> None:
    route(vendors, case)
    vinyl(client)
    while step(app):
        pass
    assert len(vendors.calls) == calls, vendors.urls()


@pytest.mark.parametrize("busy", [1, 2, 3], ids=["release-page", "release", "master-page"])
def test_musicbrainz_busy_at_each_step(
    busy: int,
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    route(vendors, "group, then master")
    asked: list[str] = []
    real = dict(vendors._answers)

    def once_busy(key: tuple[str, str, str]) -> None:
        answered = real[key][0]

        def answering(request: httpx2.Request) -> httpx2.Response:
            asked.append(str(request.url))
            if len(asked) == busy:
                return httpx2.Response(503)
            return answered(request) if callable(answered) else answered

        vendors.register(*key, answering)

    once_busy(("GET", MB, "/ws/2/url"))
    once_busy(("GET", MB, f"/ws/2/release/{mbid(1)}"))
    title = vinyl(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 0)] and len(asked) == busy
    assert not step(app)
    clock.advance(seconds=30)
    assert step(app)
    assert cover_of(client, title)["album"] is True
    # Only the call that was refused is made again.
    assert len(asked) == 4 and asked[busy - 1] == asked[busy]
    assert len(set(asked)) == 3


def test_a_broken_exact_front_never_becomes_an_album_one(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    route(vendors, "exact")
    vendors.register("GET", CAA, front(1), answer(b"not a picture"))
    title = vinyl(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 1)] and cover_of(client, title) is None
    assert not [call for call in vendors.calls if "release-group" in str(call.url)]


@pytest.mark.parametrize("master", [{}, {"master_id": 0}, {"master_id": None}, {"master_id": "x"}])
def test_no_master(
    master: dict[str, Any],
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    musicbrainz(vendors)
    vendors.json(API, "/releases/1", discogs_release(**master))
    vinyl(client)
    assert step(app)
    assert jobs(settings) == [("none", 0)]
    assert len(vendors.calls) == 2


def test_without_a_discogs_token_discogs_is_not_asked(tmp_path: Path) -> None:
    vendors = FakeVendors()
    musicbrainz(vendors)
    settings = Settings(config_dir=tmp_path)
    app = create_app(settings, hasher=cheap_hasher(), transport=vendors, background=False)
    with make_client(app) as client:
        claim(client, app)
        vinyl(client)
        assert step(app)
    assert jobs(settings) == [("none", 0)]
    assert [call.url.host for call in vendors.calls] == [MB]


def test_an_album_cover_is_marked(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    album_cover(vendors)
    wish = {"priority": 2}
    wanted = record_body(details={"discogs_id": 2}, copies=[], wishlist=wish)
    title = add(client, wanted)
    assert step(app)
    cover = cover_of(client, title)
    shown = {"type": "cover", "id": cover["id"], "source": "coverartarchive", "album": True}
    assert cover == shown
    [item] = client.get("/api/v1/titles").json()["items"]
    assert item["summary"]["cover"] == shown
    [entry] = client.get("/api/v1/wishlist").json()["items"]
    assert entry["title"]["cover"] == shown
    feed = client.get("/api/v1/sync").json()["changes"]
    [made] = [item for item in feed if item["type"] == "cover"]
    assert made["data"]["source"] == "coverartarchive:album"


def test_an_exact_cover_arriving_later_replaces_the_album_one(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    album_cover(vendors)
    title = vinyl(client, 2)
    assert step(app)
    first = cover_of(client, title)
    vendors.register("GET", CAA, front(2), answer(jpeg()))
    assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
    assert step(app)
    cover = cover_of(client, title)
    assert cover["id"] != first["id"] and cover["album"] is False
    assert near(served(client, cover), RED) and jobs(settings) == []


def test_an_album_cover_never_replaces_an_exact_one(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    album_cover(vendors)
    vendors.register("GET", CAA, front(2), answer(jpeg()), httpx2.Response(404))
    title = vinyl(client, 2)
    assert step(app)
    first = cover_of(client, title)
    assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
    assert step(app)
    assert cover_of(client, title) == first and first["album"] is False
    assert jobs(settings) == [] and len(files(settings)) == 2


def test_looking_again_asks_again(
    client: TestClient,
    account: Account,
    app: FastAPI,
    vendors: FakeVendors,
) -> None:
    musicbrainz(vendors)
    vendors.json(API, "/releases/1", discogs_release())
    title = vinyl(client)
    assert step(app)
    archive(vendors)
    assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
    assert step(app)
    assert cover_of(client, title)["album"] is False
    assert [call.url.path for call in vendors.calls].count("/ws/2/url") == 2


def test_looking_again_and_finding_nothing_keeps_the_cover(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    archive(vendors)
    title = vinyl(client)
    assert step(app)
    first = cover_of(client, title)
    musicbrainz(vendors)
    vendors.json(API, "/releases/1", discogs_release())
    assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
    assert step(app)
    assert cover_of(client, title) == first and jobs(settings) == []


def test_an_edit_that_keeps_the_number_fetches_nothing(
    client: TestClient,
    account: Account,
    app: FastAPI,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    album_cover(vendors)
    title = vinyl(client, 2)
    assert step(app)
    cover, made = cover_of(client, title), len(vendors.calls)
    changes = {
        "name": "Other",
        "year": 1991,
        "barcodes": ["4006381333931"],
        "details": {"discogs_id": 2, "artists": ["Artist Two"]},
    }
    path = f"/api/v1/titles/{title['id']}"
    reply = client.patch(path, json={"version": 1, "changes": changes})
    assert reply.status_code == 200, reply.text
    assert jobs(settings) == [] and cover_of(client, title) == cover
    assert not step(app) and len(vendors.calls) == made
