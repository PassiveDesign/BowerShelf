"""The feed returns every change and deletion exactly once across pages."""

import random
import threading
from collections.abc import Callable
from typing import Any, cast
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.security.sessions import SignedInUser
from bowershelf.store import Kind
from bowershelf.writer import Writer
from tests.conftest import PASSPHRASE, Account, FakeClock, make_client
from tests.records import add, copy, record_body

PAGE_SIZES = [1, 3, 7, 500]


def page(client: TestClient, since: str | None, limit: int) -> dict[str, Any]:
    params: dict[str, Any] = {"limit": limit}
    if since is not None:
        params["since"] = since
    response = client.get("/api/v1/sync", params=params)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    assert len(body["changes"]) <= limit
    return body


def read_feed(
    client: TestClient,
    limit: int,
    between: Callable[[], None] = lambda: None,
    since: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    changes: list[dict[str, Any]] = []
    while True:
        body = page(client, since, limit)
        changes += body["changes"]
        since = body["next"]
        if not body["has_more"]:
            return changes, str(since)
        between()


def table(app: FastAPI) -> list[tuple[int, str]]:
    with app.state.database.read() as connection:
        return [
            (row["seq"], row["op"])
            for row in connection.execute("SELECT seq, op FROM changes ORDER BY seq")
        ]


def received(changes: list[dict[str, Any]]) -> list[tuple[int, str]]:
    return [(item["seq"], item["op"]) for item in changes]


class Activity:
    """Random creates, edits and deletes of every kind, repeatable by seed."""

    def __init__(self, client: TestClient, seed: int = 1) -> None:
        self.client = client
        self.random = random.Random(seed)  # noqa: S311 - a repeatable test, not a secret
        self.number = 0
        self.tag = f"w{seed}"  # keeps location names apart between writers
        self.locations: dict[str, int] = {}
        self.titles: dict[str, int] = {}
        self.copies: dict[str, tuple[str, int]] = {}  # id -> (title id, version)
        self.entries: dict[str, tuple[str, int]] = {}  # id -> (title id, version)
        self.deleted = 0

    def step(self) -> None:
        self.number += 1
        actions = [self.new_location, self.new_title]
        if self.locations:
            actions += [self.edit_location, self.delete_location]
        if self.titles:
            actions += [self.new_copy, self.edit_title, self.edit_copy]
            actions += [self.delete_title, self.delete_copy, self.new_entry]
        if self.entries:
            actions += [self.edit_entry, self.delete_entry]
        self.random.choice(actions)()

    def new_location(self) -> None:
        name = f"Shelf {self.tag}-{self.number}"
        body = self.client.post("/api/v1/locations", json={"name": name})
        self.locations[body.json()["id"]] = 1

    def new_title(self) -> None:
        created = add(self.client, record_body(f"Album {self.number}"))
        self.titles[created["id"]] = 1
        for item in created["copies"]:
            self.copies[item["id"]] = (created["id"], 1)

    def new_copy(self) -> None:
        title_id = self.random.choice(list(self.titles))
        response = self.client.post("/api/v1/copies", json={"title_id": title_id, **copy()})
        self.copies[response.json()["id"]] = (title_id, 1)

    def _edit(self, path: str, record_id: str, version: int, changes: dict[str, Any]) -> None:
        response = self.client.patch(
            f"/api/v1/{path}/{record_id}", json={"version": version, "changes": changes}
        )
        assert response.status_code == 200, response.text

    def edit_location(self) -> None:
        record_id = self.random.choice(list(self.locations))
        version = self.locations[record_id]
        self._edit("locations", record_id, version, {"name": f"Box {self.tag}-{self.number}"})
        self.locations[record_id] = version + 1

    def edit_title(self) -> None:
        record_id = self.random.choice(list(self.titles))
        version = self.titles[record_id]
        self._edit("titles", record_id, version, {"name": f"Renamed {self.number}"})
        self.titles[record_id] = version + 1

    def edit_copy(self) -> None:
        record_id = self.random.choice(list(self.copies))
        title_id, version = self.copies[record_id]
        self._edit("copies", record_id, version, {"notes": f"Note {self.number}"})
        self.copies[record_id] = (title_id, version + 1)

    def new_entry(self) -> None:
        taken = {title_id for title_id, _ in self.entries.values()}
        free = [title_id for title_id in self.titles if title_id not in taken]
        if not free:
            self.new_title()
            return
        title_id = self.random.choice(free)
        response = self.client.post("/api/v1/wishlist", json={"title_id": title_id})
        assert response.status_code == 201, response.text
        self.entries[response.json()["id"]] = (title_id, 1)

    def edit_entry(self) -> None:
        record_id = self.random.choice(list(self.entries))
        title_id, version = self.entries[record_id]
        self._edit("wishlist", record_id, version, {"notes": f"Want {self.number}"})
        self.entries[record_id] = (title_id, version + 1)

    def delete_entry(self) -> None:
        record_id = self.random.choice(list(self.entries))
        self._delete("wishlist", record_id, self.entries.pop(record_id)[1])
        self.deleted += 1

    def _delete(self, path: str, record_id: str, version: int) -> None:
        response = self.client.delete(f"/api/v1/{path}/{record_id}?version={version}")
        assert response.status_code == 204, response.text

    def delete_location(self) -> None:
        record_id = self.random.choice(list(self.locations))
        self._delete("locations", record_id, self.locations.pop(record_id))
        self.deleted += 1

    def delete_title(self) -> None:
        record_id = self.random.choice(list(self.titles))
        self._delete("titles", record_id, self.titles.pop(record_id))
        gone = [c for c, (title_id, _) in self.copies.items() if title_id == record_id]
        for item in gone:
            del self.copies[item]
        entries = [e for e, (title_id, _) in self.entries.items() if title_id == record_id]
        for item in entries:
            del self.entries[item]
        self.deleted += 1 + len(gone) + len(entries)

    def delete_copy(self) -> None:
        record_id = self.random.choice(list(self.copies))
        title_id, version = self.copies[record_id]
        if sum(1 for other, _ in self.copies.values() if other == title_id) == 1:
            self.new_copy()
            return
        self._delete("copies", record_id, version)
        del self.copies[record_id]
        self.deleted += 1


@pytest.fixture
def busy(client: TestClient, account: Account) -> Activity:
    client.post(
        "/api/v1/users",
        json={"username": "second", "display_name": "Second", "password": PASSPHRASE},
    )
    activity = Activity(client)
    for _ in range(60):
        activity.step()
    return activity


def test_every_change_and_deletion_exactly_once(
    client: TestClient, app: FastAPI, busy: Activity
) -> None:
    expected = table(app)
    assert busy.deleted > 5
    for limit in PAGE_SIZES:
        changes, _ = read_feed(client, limit)
        assert received(changes) == expected, limit
        deletions = [(c["type"], c["id"]) for c in changes if c["op"] == "delete"]
        assert len(deletions) == len(set(deletions)) == busy.deleted
        assert all(c["data"] is None for c in changes if c["op"] == "delete")
        assert {c["type"] for c in changes} == {"user", "location", "title", "copy", "wishlist"}


@pytest.mark.parametrize("limit", PAGE_SIZES[:3])
def test_writes_between_pages(client: TestClient, app: FastAPI, busy: Activity, limit: int) -> None:
    remaining = [25]

    def write_more() -> None:
        # One write per page, and only so many, so that paging can catch up.
        if remaining[0]:
            remaining[0] -= 1
            busy.step()

    changes, _ = read_feed(client, limit, between=write_more)
    assert received(changes) == table(app)


def test_a_writer_running_during_paging(client: TestClient, app: FastAPI, busy: Activity) -> None:
    writer_client = make_client(app)
    writer_client.cookies = client.cookies
    writer = Activity(writer_client, seed=2)
    failures: list[BaseException] = []

    def write() -> None:
        try:
            for _ in range(60):
                writer.step()
        except BaseException as error:
            failures.append(error)

    thread = threading.Thread(target=write)
    thread.start()
    changes, cursor = read_feed(client, 3)
    while thread.is_alive():
        more, cursor = read_feed(client, 3, since=cursor)
        changes += more
    thread.join()
    more, cursor = read_feed(client, 3, since=cursor)
    assert not failures
    assert received(changes + more) == table(app)


def test_replaying_the_feed_gives_the_live_records(client: TestClient, busy: Activity) -> None:
    changes, _ = read_feed(client, 7)
    kinds = ("title", "copy", "location", "user", "wishlist")
    replayed: dict[str, dict[str, Any]] = {kind: {} for kind in kinds}
    for item in changes:
        if item["op"] == "delete":
            del replayed[item["type"]][item["id"]]
        else:
            replayed[item["type"]][item["id"]] = item["data"]

    titles = client.get("/api/v1/titles?limit=200").json()
    assert titles["total"] == len(titles["items"])
    copies: dict[str, Any] = {}
    for listed in titles["items"]:
        full = client.get(f"/api/v1/titles/{listed['id']}").json()
        copies |= {item["id"]: item for item in full["copies"]}
    listed = [{k: v for k, v in item.items() if k != "summary"} for item in titles["items"]]
    assert replayed["title"] == {item["id"]: item for item in listed}
    assert replayed["copy"] == copies
    assert replayed["location"] == {
        item["id"]: item for item in client.get("/api/v1/locations").json()
    }
    assert replayed["user"] == {item["id"]: item for item in client.get("/api/v1/users").json()}
    wanted = client.get("/api/v1/wishlist").json()["items"]
    assert replayed["wishlist"] == {
        item["id"]: {k: v for k, v in item.items() if k != "title"} for item in wanted
    }


def test_page_boundaries_and_an_empty_follow_up(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    add(client, record_body())  # user, title, copy: three items
    exact = page(client, "0", 3)
    assert (len(exact["changes"]), exact["has_more"]) == (3, False)
    short = page(client, None, 2)
    assert (len(short["changes"]), short["has_more"]) == (2, True)
    rest = page(client, short["next"], 1)
    assert (len(rest["changes"]), rest["has_more"]) == (1, False)
    empty = page(client, rest["next"], 200)
    assert empty == {"changes": [], "next": rest["next"], "has_more": False, "remaining": 0}


def test_what_is_left_falls_to_nothing(client: TestClient, app: FastAPI, account: Account) -> None:
    for name in ("One", "Two", "Three"):
        add(client, record_body(name))
    total = len(table(app))
    seen, since, left = 0, None, []
    while True:
        body = page(client, since, 2)
        seen += len(body["changes"])
        since = body["next"]
        left.append(body["remaining"])
        assert seen + body["remaining"] == total
        if not body["has_more"]:
            break
    assert left[-1] == 0 and left == sorted(left, reverse=True) and len(left) > 2


def test_refused_cursors(client: TestClient, account: Account) -> None:
    good = page(client, None, 200)["next"]
    feed_id, seq = good.split(":")
    for bad in ("", "1", "abc:1", f"{feed_id}:", f"{feed_id}:-1", f"{feed_id}:x"):
        response = client.get("/api/v1/sync", params={"since": bad})
        assert response.status_code == 422, bad
        assert response.json()["detail"]["code"] == "bad_cursor"
    for foreign in (f"{'0' * 32}:{seq}", f"{feed_id}:{int(seq) + 1}"):
        response = client.get("/api/v1/sync", params={"since": foreign})
        assert response.status_code == 410, foreign
        assert response.json()["detail"]["code"] == "resync_required"
    assert client.get("/api/v1/sync?limit=501").status_code == 422
    assert client.get("/api/v1/sync?limit=0").status_code == 422


def test_sign_in_is_required(client: TestClient) -> None:
    assert client.get("/api/v1/sync").status_code == 401


def test_no_secrets_in_the_feed(client: TestClient, busy: Activity) -> None:
    changes, _ = read_feed(client, 500)
    text = repr(changes)
    for secret in (
        "password",
        "token",
        "$argon2",
        PASSPHRASE,
        client.cookies["bowershelf_session"],
    ):
        assert secret not in text


def test_plays_ratings_and_statuses_are_in_the_feed_and_so_is_their_deletion(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    title = add(client, record_body())
    user = SignedInUser(account.user_id, "first", "First", True, 1, "")
    made: dict[str, dict[str, Any]] = {
        "play": {"played_on": "2026-12-31", "user_ids": [account.user_id]},
        "rating": {"user_id": account.user_id, "half_stars": 9},
        "status": {
            "user_id": account.user_id,
            "status": "finished",
            "set_at": "2026-12-31T00:00:00Z",
        },
        "playtime": {
            "user_id": account.user_id,
            "source": "steam",
            "ref": "10",
            "minutes": 90,
            "last_played_on": "2026-12-03",
            "grew_at": "2026-12-31T00:00:00Z",
        },
    }
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), app.state.registry)
        for kind, fields in made.items():
            fields |= writer.fresh(str(uuid4())) | {"title_id": title["id"]}
            if kind == "play":
                fields["app"] = None
            writer.create(cast(Kind, kind), fields)
    changes, since = read_feed(client, 2)
    for kind, fields in made.items():
        (item,) = [c for c in changes if c["type"] == kind]
        assert item["data"] == fields
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    later, _ = read_feed(client, 500, since=since)
    gone = {(c["type"], c["op"]) for c in later}
    assert {(kind, "delete") for kind in made} <= gone
