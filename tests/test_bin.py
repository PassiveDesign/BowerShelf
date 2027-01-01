"""Deleting goes to a bin: undo restores exactly that, and 30 days later it is gone."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import bin as deleted_things
from bowershelf import store
from bowershelf.config import Settings
from bowershelf.security.sessions import SignedInUser
from bowershelf.store import Kind, Record
from bowershelf.writer import Writer
from tests.conftest import PASSPHRASE, Account, FakeClock
from tests.records import EAN13, add, copy, record_body
from tests.test_photos import files, picture, upload
from tests.test_wishlist import Other, other, wanted

__all__ = ["other"]
HEADER = "X-BowerShelf-Deletion-Id"


def delete(client: TestClient, path: str, version: int = 1) -> str:
    response = client.delete(f"/api/v1/{path}?version={version}")
    assert response.status_code == 204, response.text
    return response.headers[HEADER]


def restore(client: TestClient, deletion_id: str) -> Any:
    return client.post(f"/api/v1/bin/{deletion_id}/restore")


def code(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    return str(response.json()["detail"]["code"])


def content(value: Any) -> Any:
    """A title as it reads, apart from the version and time that any write changes."""
    if isinstance(value, dict):
        return {
            key: content(item)
            for key, item in value.items()
            if key not in ("version", "updated_at")
        }
    if isinstance(value, list):
        return [content(item) for item in value]
    return value


def view(client: TestClient, title_id: str) -> Any:
    response = client.get(f"/api/v1/titles/{title_id}")
    assert response.status_code == 200, response.text
    return content(response.json())


def bin_items(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/v1/bin").json()["items"]
    return found


def place(client: TestClient, name: str = "Shelf") -> str:
    return str(client.post("/api/v1/locations", json={"name": name}).json()["id"])


@pytest.fixture
def title(client: TestClient, account: Account) -> dict[str, Any]:
    body = record_body(
        copies=[copy(notes="One"), copy(account.user_id)], barcodes=["9780261103573"]
    )
    created = add(client, body)
    for item in created["copies"]:
        assert upload(client, item["id"], picture()).status_code == 201
    client.post("/api/v1/wishlist", json={"title_id": created["id"]})
    found: dict[str, Any] = client.get(f"/api/v1/titles/{created['id']}").json()
    return found


@pytest.mark.parametrize("what", ["title", "copy", "photo", "wishlist"])
def test_each_delete_is_restored_exactly(
    client: TestClient, title: dict[str, Any], what: str
) -> None:
    before = view(client, title["id"])
    path = {
        "title": f"titles/{title['id']}",
        "copy": f"copies/{title['copies'][0]['id']}",
        "photo": f"photos/{title['photos'][0]['id']}",
        "wishlist": f"wishlist/{title['wishlist'][0]['id']}",
    }[what]
    deletion_id = delete(client, path)
    [item] = bin_items(client)
    assert (item["deletion_id"], item["type"], item["name"]) == (deletion_id, what, "Album One")
    assert item["deleted_at"] == "2026-01-01T12:00:00Z"
    assert item["expires_at"] == "2026-01-31T12:00:00Z"
    response = restore(client, deletion_id)
    assert response.status_code == 200, response.text
    assert response.json()["title_id"] == title["id"]
    assert response.json()["restored"][0]["type"] == what
    assert view(client, title["id"]) == before
    assert bin_items(client) == []
    assert code(restore(client, deletion_id), 404) == "not_found"
    [found] = client.get("/api/v1/titles?q=one").json()["items"]
    assert found["id"] == title["id"]


def test_a_location_is_restored(client: TestClient, account: Account) -> None:
    location = place(client)
    deletion_id = delete(client, f"locations/{location}")
    assert bin_items(client)[0]["name"] == "Shelf"
    assert restore(client, deletion_id).json()["title_id"] is None
    assert [item["id"] for item in client.get("/api/v1/locations").json()] == [location]


def test_an_earlier_delete_does_not_come_back_with_a_later_one(
    client: TestClient, title: dict[str, Any]
) -> None:
    first, second = title["copies"]
    alone = delete(client, f"copies/{first['id']}")
    together = delete(client, f"titles/{title['id']}")  # the same second
    assert code(restore(client, alone), 409) == "parent_deleted"
    assert restore(client, together).status_code == 200
    assert [item["id"] for item in view(client, title["id"])["copies"]] == [second["id"]]
    assert restore(client, alone).status_code == 200
    assert len(view(client, title["id"])["copies"]) == 2


def test_a_photo_needs_its_copy(client: TestClient, title: dict[str, Any]) -> None:
    photo = title["photos"][0]
    alone = delete(client, f"photos/{photo['id']}")
    delete(client, f"copies/{photo['copy_id']}")
    assert code(restore(client, alone), 409) == "parent_deleted"


def test_a_taken_name_and_a_second_entry_are_refused(
    client: TestClient, title: dict[str, Any]
) -> None:
    old = delete(client, f"locations/{place(client)}")
    place(client, "shelf")
    assert code(restore(client, old), 409) == "name_taken"
    entry = delete(client, f"wishlist/{title['wishlist'][0]['id']}")
    client.post("/api/v1/wishlist", json={"title_id": title["id"]})
    assert code(restore(client, entry), 409) == "already_on_list"


def test_only_the_owner_restores_an_entry(
    client: TestClient, title: dict[str, Any], other: Other
) -> None:
    deletion_id = delete(client, f"wishlist/{title['wishlist'][0]['id']}")
    assert code(restore(other.client, deletion_id), 403) == "not_your_list"
    assert restore(client, deletion_id).status_code == 200


def test_the_other_person_can_restore_a_title_with_entries(
    client: TestClient, account: Account, other: Other
) -> None:
    created = wanted(client)
    deletion_id = delete(client, f"wishlist/{created['wishlist'][0]['id']}")
    assert bin_items(client)[0]["type"] == "title"
    assert restore(other.client, deletion_id).status_code == 200
    assert len(view(client, created["id"])["wishlist"]) == 1


def test_a_copy_whose_location_is_gone_comes_back_without_one(
    client: TestClient, account: Account
) -> None:
    location = place(client)
    created = add(client, record_body(copies=[copy(location_id=location), copy()]))
    first = next(item for item in created["copies"] if item["location_id"])
    deletion_id = delete(client, f"copies/{first['id']}")
    delete(client, f"locations/{location}")
    assert restore(client, deletion_id).status_code == 200
    assert [item["location_id"] for item in view(client, created["id"])["copies"]] == [None, None]


def test_a_restore_is_in_the_feed_and_the_history(
    client: TestClient, title: dict[str, Any]
) -> None:
    restore(client, delete(client, f"titles/{title['id']}"))
    changes = client.get("/api/v1/sync?limit=500").json()["changes"]
    last = [c for c in changes if c["id"] == title["id"]][-1]
    assert (last["op"], last["version"], last["data"]["deleted_at"]) == ("upsert", 3, None)
    history = client.get(f"/api/v1/history/title/{title['id']}").json()
    assert history[0]["action"] == "restore"


def test_the_purge_after_thirty_days(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    clock: FakeClock,
    title: dict[str, Any],
) -> None:
    location = place(client)
    kept = add(client, record_body("Kept", copies=[copy(location_id=location), copy()]))
    in_location = next(item for item in kept["copies"] if item["location_id"])
    delete(client, f"copies/{in_location['id']}")
    delete(client, f"locations/{location}")
    delete(client, f"titles/{title['id']}")

    def purge() -> int:
        return deleted_things.purge(
            app.state.database, app.state.photos, app.state.covers.files, clock.now()
        )

    clock.advance(days=30)
    assert purge() == 0
    assert len(files(settings)) == 4
    clock.advance(seconds=1)
    assert purge() == 8  # a title, three copies, two photos, an entry and a location
    # A month without a visit ends the session.
    again = {"username": "first", "password": PASSPHRASE}
    assert client.post("/api/v1/session", json=again).status_code == 200
    assert bin_items(client) == []
    assert files(settings) == []
    with app.state.database.read() as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        counts = {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
            for table in ("titles", "copies", "photos", "wishlist_entries", "locations")
        }
    assert counts == {
        "titles": 1,
        "copies": 1,
        "photos": 0,
        "wishlist_entries": 0,
        "locations": 0,
    }
    # A device that starts now still learns of the deletion, and of nothing else about it.
    changes = client.get("/api/v1/sync?limit=500").json()["changes"]
    assert [c["op"] for c in changes if c["id"] == title["id"]] == ["delete"]
    assert client.get(f"/api/v1/history/title/{title['id']}").status_code == 200


def written(
    app: FastAPI, clock: FakeClock, actor: str, record_kind: Kind, /, **fields: Any
) -> Record:
    """A record as the server writes it, without going through a route."""
    with app.state.database.write() as connection:
        user = SignedInUser(actor, "first", "First", True, 1, "")
        writer = Writer(connection, user, clock.now(), app.state.registry)
        made = {**writer.fresh(str(uuid4())), **fields}
        writer.create(record_kind, made)
    return made


def removed(app: FastAPI, clock: FakeClock, user_id: str, kind: Kind, record: Record) -> str:
    with app.state.database.write() as connection:
        user = SignedInUser(user_id, "first", "First", True, 1, "")
        writer = Writer(connection, user, clock.now(), app.state.registry)
        deletion_id = uuid4().hex
        writer.remove(kind, record, deletion_id)
    return deletion_id


def a_scan(app: FastAPI, clock: FakeClock, user_id: str, title_id: str | None = None) -> Record:
    return written(
        app,
        clock,
        user_id,
        "scan",
        user_id=user_id,
        code=EAN13,
        owner="shared",
        note="From the shop",
        title_id=title_id,
    )


def test_only_a_dismissed_scan_is_listed_and_restored(
    client: TestClient, app: FastAPI, clock: FakeClock, account: Account
) -> None:
    user = account.user_id
    dismissed = removed(app, clock, user, "scan", a_scan(app, clock, user))
    title = add(client, record_body())
    used = removed(app, clock, user, "scan", a_scan(app, clock, user, title["id"]))
    flag = written(
        app, clock, user, "duplicate", kind="title", first_id=title["id"], second_id=title["id"]
    )
    kept_both = removed(app, clock, user, "duplicate", flag)

    [item] = bin_items(client)
    assert client.get("/api/v1/bin").json()["total"] == 1
    assert (item["deletion_id"], item["type"]) == (dismissed, "scan")
    assert (item["name"], item["detail"]) == (EAN13, "From the shop")
    for hidden in (used, kept_both):
        assert code(restore(client, hidden), 404) == "not_found"
    response = restore(client, dismissed)
    assert response.status_code == 200, response.text
    assert response.json()["title_id"] is None
    assert [entry["type"] for entry in response.json()["restored"]] == ["scan"]
    assert bin_items(client) == []


def test_scans_and_flags_are_purged_after_thirty_days(
    client: TestClient, app: FastAPI, clock: FakeClock, account: Account
) -> None:
    user = account.user_id
    title = add(client, record_body())
    removed(app, clock, user, "scan", a_scan(app, clock, user))
    removed(app, clock, user, "scan", a_scan(app, clock, user, title["id"]))
    flag = written(
        app, clock, user, "duplicate", kind="title", first_id=title["id"], second_id=title["id"]
    )
    removed(app, clock, user, "duplicate", flag)
    clock.advance(days=30, seconds=1)
    assert (
        deleted_things.purge(
            app.state.database, app.state.photos, app.state.covers.files, clock.now()
        )
        == 3
    )
    with app.state.database.read() as connection:
        for table in ("scans", "duplicates"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608


def test_the_purge_runs_when_the_server_starts(
    app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    ran: list[int] = []

    def fail(*_: object) -> None:
        ran.append(1)
        raise RuntimeError("no")

    monkeypatch.setattr(deleted_things, "purge", fail)
    with TestClient(app) as client:
        assert client.get("/api/health").status_code == 200
        for _ in range(100):
            if ran:
                break
            client.get("/api/health")
    assert ran


def test_paging(client: TestClient, account: Account, clock: FakeClock) -> None:
    for number in range(3):
        delete(client, f"locations/{place(client, f'Shelf {number}')}")
        clock.advance(minutes=1)
    page = client.get("/api/v1/bin?limit=2&offset=1").json()
    assert page["total"] == 3
    assert [item["name"] for item in page["items"]] == ["Shelf 1", "Shelf 0"]


def test_the_bin_says_the_category(client: TestClient, account: Account) -> None:
    title = add(client, record_body("Named", copies=[copy(), copy()]))
    location = client.post("/api/v1/locations", json={"name": "Shelf"}).json()
    delete(client, f"copies/{title['copies'][0]['id']}")
    delete(client, f"locations/{location['id']}")
    delete(client, f"titles/{title['id']}")
    items = client.get("/api/v1/bin").json()["items"]
    assert {(item["type"], item["category"]) for item in items} == {
        ("title", "vinyl"),
        ("copy", "vinyl"),
        ("location", None),
    }


def opinions(app: FastAPI, clock: FakeClock, user_id: str, title_id: str) -> list[Record]:
    """A play, a rating and a status of one title."""
    return [
        written(
            app,
            clock,
            user_id,
            "play",
            title_id=title_id,
            played_on="2026-12-31",
            user_ids=[user_id],
            app=None,
        ),
        written(app, clock, user_id, "rating", title_id=title_id, user_id=user_id, half_stars=7),
        written(
            app,
            clock,
            user_id,
            "status",
            title_id=title_id,
            user_id=user_id,
            status=None,
            set_at="2026-12-31T00:00:00Z",
        ),
        written(
            app,
            clock,
            user_id,
            "playtime",
            title_id=title_id,
            user_id=user_id,
            source="steam",
            ref="10",
            minutes=90,
            last_played_on=None,
            grew_at=None,
        ),
    ]


def kept_of(app: FastAPI, title_id: str) -> list[int]:
    with app.state.database.read() as connection:
        return [
            len(read(connection, title_id))
            for read in (
                store.live_plays,
                store.ratings_of,
                store.statuses_of,
                store.playtimes_of,
            )
        ]


def test_plays_ratings_and_statuses_go_and_come_back_with_their_title(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, title: dict[str, Any]
) -> None:
    opinions(app, clock, account.user_id, title["id"])
    assert kept_of(app, title["id"]) == [1, 1, 1, 1]
    deletion = delete(client, f"titles/{title['id']}")
    assert kept_of(app, title["id"]) == [0, 0, 0, 0]
    (item,) = bin_items(client)
    assert item["detail"].endswith("1 play")
    assert restore(client, deletion).status_code == 200
    assert kept_of(app, title["id"]) == [1, 1, 1, 1]


def test_a_play_alone_is_in_the_bin(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, title: dict[str, Any]
) -> None:
    play = opinions(app, clock, account.user_id, title["id"])[0]
    deletion = removed(app, clock, account.user_id, "play", play)
    (item,) = bin_items(client)
    assert (item["type"], item["name"], item["detail"]) == (
        "play",
        title["name"],
        "Played 2026-12-31",
    )
    delete(client, f"titles/{title['id']}")
    assert code(restore(client, deletion), 409) == "parent_deleted"
    later = next(one for one in bin_items(client) if one["type"] == "title")
    assert restore(client, later["deletion_id"]).status_code == 200
    assert kept_of(app, title["id"]) == [0, 1, 1, 1]
    assert restore(client, deletion).status_code == 200
    assert kept_of(app, title["id"]) == [1, 1, 1, 1]


def test_purge_takes_them(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, title: dict[str, Any]
) -> None:
    opinions(app, clock, account.user_id, title["id"])
    delete(client, f"titles/{title['id']}")
    clock.advance(days=31)
    deleted_things.purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    with app.state.database.read() as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        for table in ("plays", "ratings", "statuses", "playtimes", "titles"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
