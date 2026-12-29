"""A whole import from BoardGameGeek, over HTTP. Every game and name here is invented."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.api import imports as imports_api
from bowershelf.api.catalogue import create_copy_of
from bowershelf.config import Settings
from tests.bgg_fake import QUEUED, Bgg, build, drain, text
from tests.conftest import PASSPHRASE, FakeClock, FakeVendors, claim, make_client
from tests.records import add, copy
from tests.test_covers import jpeg
from tests.vendor_replies import bgg_collection, bgg_entry

JOBS = "/api/v1/imports/jobs"


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={"BOWERSHELF_BGG_TOKEN": "invented"})


@pytest.fixture
def app(settings: Settings, clock: FakeClock, vendors: FakeVendors) -> FastAPI:
    return build(settings, clock, vendors)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with make_client(app) as test_client:
        claim(test_client, app)
        yield test_client


@pytest.fixture
def user(app: FastAPI, client: TestClient) -> str:
    with app.state.database.read() as connection:
        return str(connection.execute("SELECT id FROM users").fetchone()[0])


@pytest.fixture
def bgg(vendors: FakeVendors, clock: FakeClock) -> Bgg:
    return Bgg(vendors, clock)


class Import:
    """One person's way through an import."""

    def __init__(self, app: FastAPI, client: TestClient, clock: FakeClock) -> None:
        self.app, self.client, self.clock = app, client, clock
        self.id = ""

    def start(self, expect: int = 201, **body: Any) -> dict[str, Any]:
        self.id = body.get("id") or str(uuid4())
        sent = {
            "id": self.id,
            "category": "board_game",
            "importer": "bgg",
            "account": "invented",
            "owner": "shared",
            **body,
        }
        reply = self.client.post(JOBS, json=sent)
        assert reply.status_code == expect, reply.text
        result: dict[str, Any] = reply.json()
        return result

    def job(self) -> dict[str, Any]:
        result: dict[str, Any] = self.client.get(f"{JOBS}/current").json()
        return result

    def preview(self) -> dict[str, Any]:
        reply = self.client.get(f"{JOBS}/{self.id}/preview")
        assert reply.status_code == 200, reply.text
        result: dict[str, Any] = reply.json()
        return result

    def ready(self, **body: Any) -> dict[str, Any]:
        self.start(**body)
        drain(self.app, self.clock)
        return self.preview()

    def confirm(
        self, preview: dict[str, Any], lines: list[int] | None = None, **body: Any
    ) -> httpx2.Response:
        """With what the page ticks, unless told which."""
        if lines is None:
            lines = [r["line"] for r in preview["new"] if not r["have"] and not r["namesake"]]
        sent = {"digest": preview["digest"], "add": lines, "change": [], **body}
        return self.client.post(f"{JOBS}/{self.id}/confirm", json=sent)

    def run(self, **body: Any) -> dict[str, Any]:
        reply = self.confirm(self.ready(**body))
        assert reply.status_code == 201, reply.text
        result: dict[str, Any] = reply.json()
        return result


@pytest.fixture
def way(app: FastAPI, client: TestClient, clock: FakeClock, bgg: Bgg) -> Import:
    return Import(app, client, clock)


def titles(client: TestClient) -> list[dict[str, Any]]:
    listed = client.get("/api/v1/titles?category=board_game&limit=200").json()["items"]
    return [client.get(f"/api/v1/titles/{item['id']}").json() for item in listed]


def table(app: FastAPI, name: str) -> int:
    with app.state.database.read() as connection:
        return int(connection.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])  # noqa: S608


def game(name: str, number: int | None = None, **more: Any) -> dict[str, Any]:
    details = {} if number is None else {"bgg_id": number}
    body = {"category": "board_game", "name": name, "details": details, "copies": [copy()]}
    return {**body, **more}


def test_a_preview_changes_nothing_but_the_job_and_the_cache(way: Import, app: FastAPI) -> None:
    before = [table(app, name) for name in ("titles", "copies", "changes", "import_rows")]
    preview = way.ready()
    assert [table(app, name) for name in ("titles", "copies", "changes", "import_rows")] == before
    assert preview["counts"]["new"] == 2 and preview["notes"] == [] and preview["again"] == 0
    assert preview["new"][0] == {
        "line": 1,
        "name": "Tableau 1",
        "detail": "1995",
        "quantity": 1,
        "price_cents": None,
        "have": 0,
        "similar": False,
        "namesake": False,
    }


def test_a_whole_import_with_location_and_owner(
    way: Import,
    app: FastAPI,
    client: TestClient,
    bgg: Bgg,
    settings: Settings,
    user: str,
) -> None:
    shelf = client.post("/api/v1/locations", json={"name": "Shelf"}).json()["id"]
    bgg.base = [text(bgg_collection(bgg_entry(1, collid=1, versions=("Second edition",))))]
    bgg.expansion = [text(bgg_collection(bgg_entry(3, collid=3, subtype="boardgameexpansion")))]
    started = way.start(owner=user, location_id=shelf)
    assert (started["state"], started["owner"], started["location_id"]) == ("asking", user, shelf)
    drain(app, way.clock)
    job = way.job()  # read again, the job gives its owner and location
    assert (job["state"], job["owner"], job["location_id"]) == ("ready", user, shelf)
    preview = way.preview()
    reply = way.confirm(preview, location_id=shelf)
    assert reply.status_code == 201, reply.text
    assert (reply.json()["titles_added"], reply.json()["added"]) == (2, 2)
    made = {title["name"]: title for title in titles(client)}
    assert made["Tableau 1"]["details"]["edition"] == "Second edition"
    assert made["Tableau 1"]["details"]["bgg_id"] == 1
    assert made["Tableau 3"]["details"]["expansion_of"] == "Base One"
    assert "edition" not in made["Tableau 3"]["details"]
    for title in made.values():
        [one] = title["copies"]
        assert (one["owner"], one["location_id"], one["quantity"]) == (user, shelf, 1)
    assert way.job()["state"] == "done" and table(app, "import_job_rows") == 0
    # No picture of theirs is stored or asked for, unless switched on.
    for folder in ("photos", "covers"):
        assert list((settings.config_dir / folder).rglob("*.*")) == []
    assert table(app, "cover_jobs") == 0


def test_an_edition_is_never_added_to_a_title_that_was_there(
    way: Import,
    client: TestClient,
    bgg: Bgg,
) -> None:
    add(client, game("Mine", 1))
    bgg.base = [text(bgg_collection(bgg_entry(1, versions=("Second edition",))))]
    preview = way.ready()
    assert preview["new"][0]["have"] == 1
    assert way.confirm(preview, [1]).status_code == 201
    [title] = titles(client)
    assert title["name"] == "Mine" and "edition" not in title["details"]
    assert len(title["copies"]) == 2  # ticked anyway: a copy on that same title


def test_the_same_import_twice_adds_nothing_and_two_entries_are_two_copies(
    way: Import,
    client: TestClient,
    bgg: Bgg,
) -> None:
    bgg.base = [text(bgg_collection(bgg_entry(1, collid=1), bgg_entry(1, collid=2)))]
    assert way.run()["added"] == 2
    again = way.ready()
    assert again["counts"]["new"] == 0 and again["counts"]["same"] == 2
    assert again["missing"] == [] and again["earlier"] == []
    assert way.confirm(again).json()["added"] == 0
    [title] = titles(client)
    assert len(title["copies"]) == 2


def test_the_same_collection_for_another_owner_says_so(
    way: Import,
    user: str,
) -> None:
    way.run()
    preview = way.ready(owner=user)
    assert [row["owner"] for row in preview["earlier"]] == ["shared"]
    assert [row["have"] for row in preview["new"]] == [1, 1]  # another owner's copy counts


def test_gone_is_listed_and_stays_and_deleted_here_is_removed(
    way: Import,
    client: TestClient,
    bgg: Bgg,
    clock: FakeClock,
) -> None:
    bgg.owns(1, 2, 3)
    way.run()
    bgg.owns(1, 2)
    first = next(title for title in titles(client) if title["name"] == "Tableau 1")
    gone = client.delete(f"/api/v1/titles/{first['id']}?version={first['version']}")
    assert gone.status_code == 204, gone.text
    preview = way.ready()
    assert [row["name"] for row in preview["missing"]] == ["Tableau 3"]
    assert [row["name"] for row in preview["removed"]] == ["Tableau 1"]
    assert preview["new"] == []
    assert way.confirm(preview).status_code == 201
    assert sum(len(title["copies"]) for title in titles(client)) == 2


def test_a_change_after_the_preview_is_refused(
    way: Import,
    client: TestClient,
    bgg: Bgg,
) -> None:
    way.run()
    bgg.owns(1, 2, 3)
    preview = way.ready()
    held = titles(client)[0]["copies"][0]
    changes = {"version": held["version"], "changes": {"notes": "Touched"}}
    assert client.patch(f"/api/v1/copies/{held['id']}", json=changes).status_code == 200
    reply = way.confirm(preview)
    assert (reply.status_code, reply.json()["detail"]["code"]) == (409, "preview_changed")
    assert way.job()["state"] == "ready"


def test_a_game_added_by_hand_before(way: Import, client: TestClient) -> None:
    add(client, game("Mine", 1))
    add(client, game("tableau 2"))  # no BoardGameGeek id: pointed out, never joined
    preview = way.ready()
    assert [(row["have"], row["namesake"]) for row in preview["new"]] == [(1, False), (0, True)]
    assert way.confirm(preview).json()["added"] == 0
    preview = way.ready()
    assert way.confirm(preview, [1, 2]).json() | {"batch_id": ""} == {
        "batch_id": "",
        "titles_added": 1,
        "added": 2,
        "changed": 0,
    }
    assert sorted(title["name"] for title in titles(client)) == ["Mine", "Tableau 2", "tableau 2"]


def test_a_wishlist_only_title_is_used(
    way: Import,
    client: TestClient,
    bgg: Bgg,
) -> None:
    wished = add(client, game("Wanted", 1, copies=[], wishlist={}))
    bgg.owns(1)
    assert way.run()["titles_added"] == 0
    [title] = titles(client)
    assert title["id"] == wished["id"] and len(title["copies"]) == 1


@pytest.mark.parametrize(
    ("reply", "state", "note"),
    [
        (httpx2.Response(418), "failed", ""),
        (text(bgg_collection()), "failed", ""),
        (text(bgg_collection(bgg_entry(1, collid=1), total=5)), "ready", "said 5 entries"),
        (
            text(bgg_collection(bgg_entry(1, collid=1), bgg_entry(None))),
            "ready",
            "could not be read",
        ),
        (text(bgg_collection(bgg_entry(None), bgg_entry(None))), "ready", "could not be read"),
    ],
    ids=["failed", "empty", "partial", "one without an id", "all without an id"],
)
def test_a_failed_empty_or_partial_reply_never_reads_as_removed(
    way: Import,
    app: FastAPI,
    bgg: Bgg,
    reply: httpx2.Response,
    state: str,
    note: str,
) -> None:
    way.run()
    bgg.base = [reply]
    way.clock.advance(hours=25)  # past the cache
    way.start()
    drain(app, way.clock)
    assert way.job()["state"] == state
    if state == "ready":
        preview = way.preview()
        assert preview["missing"] == [] and preview["counts"]["missing"] == 0
        assert any(note in one for one in preview["notes"])


def test_a_kind_that_sent_nothing_is_said_only_when_some_were_imported(
    way: Import,
    bgg: Bgg,
) -> None:
    bgg.expansion = [text(bgg_collection(bgg_entry(3, subtype="boardgameexpansion")))]
    assert way.ready()["notes"] == []
    way.run()
    bgg.expansion = [text(bgg_collection())]
    preview = way.ready()
    assert preview["missing"] == []
    assert preview["notes"] == [
        "BoardGameGeek listed no expansions this time,"
        " so those imported before are not listed as gone"
    ]


def test_what_could_not_be_matched_is_picked_up_by_again(
    way: Import,
    app: FastAPI,
    bgg: Bgg,
) -> None:
    bgg.unknown = {2}
    preview = way.ready()
    assert [row["name"] for row in preview["unmatched"]] == ["Tableau 2"]
    assert preview["unmatched"][0]["reason"] == "BoardGameGeek has no details for this game"
    assert preview["again"] == 1
    bgg.unknown = set()
    reply = way.client.post(f"{JOBS}/{way.id}/again")
    assert (reply.status_code, reply.json()["state"]) == (200, "details")
    drain(app, way.clock)
    preview = way.preview()
    assert preview["unmatched"] == [] and preview["again"] == 0
    assert way.confirm(preview).json()["added"] == 2


def test_the_unmatched_one_comes_with_a_later_import(
    way: Import,
    bgg: Bgg,
) -> None:
    bgg.unknown = {2}
    assert way.run()["added"] == 1
    bgg.unknown = set()
    preview = way.ready()
    assert [row["name"] for row in preview["new"]] == ["Tableau 2"]
    assert preview["counts"]["same"] == 1


def test_confirm_twice_is_one_import(way: Import, app: FastAPI) -> None:
    preview = way.ready()
    first, second = way.confirm(preview), way.confirm(preview)
    assert first.status_code == second.status_code == 201
    assert first.json() == second.json() == way.job()["result"]
    assert table(app, "import_batches") == 1 and table(app, "copies") == 2


def test_a_failure_in_the_middle_writes_nothing(
    way: Import, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    preview = way.ready()
    real = create_copy_of
    made: list[int] = []

    def fail(*args: Any) -> Any:
        if made:
            raise RuntimeError("the second one")
        made.append(1)
        return real(*args)

    monkeypatch.setattr(imports_api, "create_copy_of", fail)
    with pytest.raises(RuntimeError):
        way.confirm(preview)
    assert [table(app, name) for name in ("titles", "copies", "import_batches")] == [0, 0, 0]
    assert way.job()["state"] == "ready"


def test_two_people_at_once(
    way: Import, app: FastAPI, client: TestClient, clock: FakeClock, user: str
) -> None:
    body = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    made = client.post("/api/v1/users", json=body)
    assert made.status_code == 201, made.text
    with make_client(app) as other:
        signed = other.post("/api/v1/session", json={"username": "second", "password": PASSPHRASE})
        assert signed.status_code == 200, signed.text
        theirs = Import(app, other, clock)
        way.start(owner=user)
        theirs.start(owner=made.json()["id"])
        drain(app, clock)
        mine, their = way.preview(), theirs.preview()
        assert way.confirm(mine).status_code == 201
        reply = theirs.confirm(their)
        assert (reply.status_code, reply.json()["detail"]["code"]) == (409, "preview_changed")
        assert [row["have"] for row in theirs.preview()["new"]] == [1, 1]
        # Another person's job is not there for them.
        assert other.get(f"{JOBS}/{way.id}/preview").status_code == 404
        assert other.delete(f"{JOBS}/{way.id}").status_code == 404
        assert other.post(f"{JOBS}/{way.id}/again").status_code == 404
        assert theirs.job()["id"] == theirs.id


def test_a_second_tap_and_a_working_job(way: Import, bgg: Bgg) -> None:
    bgg.base = [QUEUED]
    first = way.start()
    same = way.start(200, id=way.id, account="someone else")
    assert same["id"] == first["id"]
    refused = way.start(409)["detail"]
    assert (refused["code"], refused["job"]["id"]) == ("import_running", first["id"])
    assert way.client.get(f"{JOBS}/{first['id']}/preview").status_code == 409
    assert way.client.delete(f"{JOBS}/{first['id']}").status_code == 204
    assert way.job() is None


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"importer": "other"}, "unknown_import"),
        ({"category": "magic"}, "unknown_import"),
        ({"owner": "00000000-0000-4000-8000-000000000001"}, "unknown_owner"),
        ({"location_id": "00000000-0000-4000-8000-000000000001"}, "unknown_location"),
    ],
)
def test_what_cannot_be_started(way: Import, body: dict[str, str], code: str) -> None:
    assert way.start(422, **body)["detail"]["code"] == code
    assert way.job() is None


@pytest.mark.parametrize("account", ["", "   ", "a" * 101, "a\nb"])
def test_a_username_that_is_not_one(way: Import, account: str) -> None:
    way.start(422, account=account)
    assert way.job() is None


def test_a_location_deleted_meanwhile(way: Import, client: TestClient) -> None:
    shelf = client.post("/api/v1/locations", json={"name": "Shelf"}).json()
    preview = way.ready(location_id=shelf["id"])
    gone = client.delete(f"/api/v1/locations/{shelf['id']}?version={shelf['version']}")
    assert gone.status_code == 204, gone.text
    reply = way.confirm(preview, location_id=shelf["id"])
    assert (reply.status_code, reply.json()["detail"]["code"]) == (422, "unknown_location")
    assert way.job()["state"] == "ready"


class TestWithoutAKey:
    @pytest.fixture
    def settings(self, tmp_path: Path) -> Settings:
        return Settings(config_dir=tmp_path)

    def test_nothing_is_started(self, way: Import) -> None:
        refused = way.start(409)["detail"]
        assert refused["code"] == "lookup_not_configured"
        assert "BOWERSHELF_BGG_TOKEN" in refused["message"]
        assert way.job() is None


def test_calls_for_a_preview_and_a_confirm_of_45_games(
    way: Import,
    bgg: Bgg,
    vendors: FakeVendors,
) -> None:
    bgg.owns(*range(1, 46))
    preview = way.ready()
    paths = [call.url.path for call in vendors.calls]
    assert paths.count("/xmlapi2/collection") == 2 and paths.count("/xmlapi2/thing") == 3
    assert len(paths) == 5
    assert way.confirm(preview).json()["added"] == 45
    assert len(vendors.calls) == 5  # none once the preview is ready
    way.ready()
    assert len(vendors.calls) == 7  # within a day, only the collection again
    print("CALLS import of 45", 5, "then", 2)


def test_an_import_of_200_games_while_covers_are_fetched(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, bgg: Bgg
) -> None:
    keys = {"BOWERSHELF_BGG_TOKEN": "invented"}
    settings = Settings(config_dir=tmp_path, lookup_keys=keys, store_covers=("bgg",))
    app = build(settings, clock, vendors)
    vendors.register(
        "GET", "cf.geekdo-images.com", "/thumb.jpg", httpx2.Response(200, content=jpeg())
    )
    bgg.owns(*range(101, 301))
    with make_client(app) as client:
        claim(client, app)
        for number in range(1, 11):
            add(client, game(f"Before {number}", number))
        way = Import(app, client, clock)
        way.start()
        while True:
            app.state.covers.step()  # in between the import's own steps
            wait = app.state.import_jobs.step()
            if wait is None:
                break
            clock.advance(seconds=wait)
        preview = way.preview()
        app.state.covers.step()
        assert way.confirm(preview).status_code == 201
        assert table(app, "titles") == 210
        asked = len(bgg.batches)
        while app.state.covers.step():
            pass
        assert len(bgg.batches) == asked  # no further call for details
        assert table(app, "covers") == 210 and table(app, "cover_jobs") == 0
