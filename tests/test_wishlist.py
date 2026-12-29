"""Wishlists are personal and visible to both; the mark is hidden from the list's owner."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.conftest import PASSPHRASE, Account, make_client
from tests.records import add, copy, record_body
from tests.test_photos import picture, upload


@dataclass
class Other:
    client: TestClient
    user_id: str


@pytest.fixture
def other(client: TestClient, app: FastAPI, account: Account) -> Iterator[Other]:
    body = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    user_id = client.post("/api/v1/users", json=body).json()["id"]
    with make_client(app) as second:
        signed = second.post("/api/v1/session", json={"username": "second", "password": PASSPHRASE})
        assert signed.status_code == 200
        yield Other(second, user_id)


def code(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    return str(response.json()["detail"]["code"])


def wanted(client: TestClient, name: str = "Wanted", **fields: Any) -> dict[str, Any]:
    """A title that is only on the client's own list."""
    return add(client, record_body(name, copies=[], wishlist=fields))


def entry_of(title: dict[str, Any]) -> dict[str, Any]:
    [entry] = title["wishlist"]
    found: dict[str, Any] = entry
    return found


def items(client: TestClient, user_id: str) -> list[dict[str, Any]]:
    response = client.get("/api/v1/wishlist", params={"user": user_id})
    assert response.status_code == 200, response.text
    found: list[dict[str, Any]] = response.json()["items"]
    return found


def test_a_title_needs_a_copy_or_a_place_on_a_list(client: TestClient, account: Account) -> None:
    body = record_body(copies=[])
    assert code(client.post("/api/v1/titles", json=body), 422) == "copy_or_wishlist_required"
    title = wanted(client, target_price_cents=1500, link="https://shop.example.test/a")
    entry = entry_of(title)
    assert title["copies"] == [] and title["photos"] == []
    assert (entry["user_id"], entry["priority"], entry["currency"]) == (account.user_id, 2, "AUD")
    assert "marked_by" not in entry
    assert client.get(f"/api/v1/titles/{title['id']}").json() == title


def test_lists_are_personal_and_ordered(client: TestClient, account: Account, other: Other) -> None:
    wanted(client, "Later", priority=3)
    wanted(client, "Soon", priority=1)
    owned = add(client, record_body("Owned"))
    added = other.client.post("/api/v1/wishlist", json={"title_id": owned["id"]})
    assert added.status_code == 201 and added.json()["user_id"] == other.user_id
    assert [item["title"]["name"] for item in items(client, account.user_id)] == ["Soon", "Later"]
    [theirs] = items(client, other.user_id)
    assert theirs["marked_by"] is None
    assert theirs["title"]["name"] == "Owned"
    assert len(theirs["title"]["copies"]) == 1
    again = other.client.post("/api/v1/wishlist", json={"title_id": owned["id"]})
    assert code(again, 409) == "already_on_list"


def test_only_its_owner_changes_an_entry(
    client: TestClient, account: Account, other: Other
) -> None:
    entry = entry_of(wanted(client))
    path = f"/api/v1/wishlist/{entry['id']}"
    for version in (1, 9):
        body = {"version": version, "changes": {"priority": 1}}
        assert code(other.client.patch(path, json=body), 403) == "not_your_list"
        assert code(other.client.delete(f"{path}?version={version}"), 403) == "not_your_list"
        got = other.client.post(f"{path}/got-it", json={"version": version, "copy": copy()})
        assert code(got, 403) == "not_your_list"
    saved = client.patch(path, json={"version": 1, "changes": {"notes": "Blue one"}})
    assert (saved.status_code, saved.json()["version"]) == (200, 2)
    stale = client.patch(path, json={"version": 1, "changes": {"notes": "Red"}})
    assert code(stale, 409) == "stale_version"


@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "ftp://shop.example.test",
        "shop.example.test",
        "https://",
        "http://[",
        "https://shop.example.test/" + "a" * 2000,
    ],
)
def test_bad_links_are_refused(client: TestClient, account: Account, link: str) -> None:
    body = record_body(copies=[], wishlist={"link": link})
    assert code(client.post("/api/v1/titles", json=body), 422) == "bad_link"
    assert client.get("/api/v1/titles").json()["total"] == 0


def test_money_follows_the_copy_rules(client: TestClient, account: Account) -> None:
    body = record_body(copies=[], wishlist={"currency": "AUD"})
    assert code(client.post("/api/v1/titles", json=body), 422) == "currency_without_price"
    entry = entry_of(wanted(client, target_price_cents=100, currency="NZD"))
    path = f"/api/v1/wishlist/{entry['id']}"
    saved = client.patch(path, json={"version": 1, "changes": {"target_price_cents": None}})
    assert saved.json()["currency"] is None
    long = client.patch(path, json={"version": 2, "changes": {"notes": "x" * 10_001}})
    assert code(long, 422) == "invalid_changes"


def test_got_it_makes_a_copy_and_removes_the_entry(
    client: TestClient, account: Account, other: Other
) -> None:
    title = wanted(client)
    entry = entry_of(title)
    path = f"/api/v1/wishlist/{entry['id']}/got-it"
    bad = client.post(path, json={"version": 1, "copy": copy(quantity=2)})
    assert code(bad, 422) == "stacks_not_allowed"
    assert len(items(client, account.user_id)) == 1
    stale = client.post(path, json={"version": 2, "copy": copy()})
    assert code(stale, 409) == "stale_version"
    got = client.post(path, json={"version": 1, "copy": copy(account.user_id)})
    assert got.status_code == 200, got.text
    assert [item["owner"] for item in got.json()["copies"]] == [account.user_id]
    assert got.json()["wishlist"] == []
    assert items(client, account.user_id) == []


def test_a_title_keeps_a_copy_or_an_entry(
    client: TestClient, account: Account, other: Other
) -> None:
    title = add(client, record_body())
    copy_path = f"/api/v1/copies/{title['copies'][0]['id']}"
    assert code(client.delete(f"{copy_path}?version=1"), 409) == "last_copy"
    entry = client.post("/api/v1/wishlist", json={"title_id": title["id"]}).json()
    assert client.delete(f"{copy_path}?version=1").status_code == 204
    assert client.get(f"/api/v1/titles/{title['id']}").json()["copies"] == []
    gone = client.delete(f"/api/v1/wishlist/{entry['id']}?version=1")
    assert gone.status_code == 204
    assert client.get(f"/api/v1/titles/{title['id']}").status_code == 404


def test_deleting_one_of_two_entries_keeps_the_title(
    client: TestClient, account: Account, other: Other
) -> None:
    title = wanted(client)
    theirs = other.client.post("/api/v1/wishlist", json={"title_id": title["id"]}).json()
    client.delete(f"/api/v1/wishlist/{entry_of(title)['id']}?version=1")
    assert client.get(f"/api/v1/titles/{title['id']}").status_code == 200
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    assert items(other.client, other.user_id) == []
    stale = other.client.delete(f"/api/v1/wishlist/{theirs['id']}?version=1")
    assert code(stale, 409) == "stale_version"


def test_marking(client: TestClient, app: FastAPI, account: Account, other: Other) -> None:
    entry = entry_of(wanted(client))
    path = f"/api/v1/wishlist/{entry['id']}/mark"
    assert code(client.put(path), 403) == "own_entry"
    assert code(client.delete(path), 403) == "own_entry"
    assert other.client.put(path).status_code == 204
    assert other.client.put(path).status_code == 204
    assert code(client.put(path), 403) == "own_entry"
    assert code(client.delete(path), 403) == "own_entry"
    assert items(other.client, account.user_id)[0]["marked_by"] == other.user_id
    title = other.client.get(f"/api/v1/titles/{entry['title_id']}").json()
    assert entry_of(title)["marked_by"] == other.user_id

    third = {"username": "third", "display_name": "Third", "password": PASSPHRASE}
    client.post("/api/v1/users", json=third)
    with make_client(app) as third_client:
        third_client.post("/api/v1/session", json={"username": "third", "password": PASSPHRASE})
        assert code(third_client.put(path), 409) == "already_marked"
        assert code(third_client.delete(path), 409) == "already_marked"

    assert other.client.delete(path).status_code == 204
    assert other.client.delete(path).status_code == 204
    assert items(other.client, account.user_id)[0]["marked_by"] is None


def every_get(app: FastAPI, client: TestClient, real: dict[str, list[str]]) -> dict[str, str]:
    """Call each GET operation the API documents, with every real id that fits it."""
    replies = {}
    for path, operations in app.openapi()["paths"].items():
        if "get" not in operations:
            continue
        urls = [path]
        for name in re.findall(r"\{([^}]+)\}", path):
            assert name in real, f"give a real value for {name} in {path}"
            urls = [url.replace(f"{{{name}}}", value) for url in urls for value in real[name]]
        for url in urls:
            replies[url] = client.get(url).text
    return replies


def test_the_mark_never_reaches_the_lists_owner(
    client: TestClient, app: FastAPI, account: Account, other: Other
) -> None:
    title = wanted(client)
    owned = add(client, record_body("Owned"))
    photo = upload(client, owned["copies"][0]["id"], picture()).json()
    entry = entry_of(title)
    location = client.post("/api/v1/locations", json={"name": "Shelf"}).json()
    real = {
        "title_id": [title["id"]],
        "photo_id": [photo["id"]],
        "job_id": [str(uuid4())],  # an import's preview holds no wishlist
        "cover_id": [photo["id"]],
        "key": ["vinyl", "magic"],
        "filter_key": ["genre", "finish"],
        "entity_type": ["title", "user", "location"],
        "entity_id": [title["id"], account.user_id, location["id"]],
    }

    def seen() -> dict[str, str]:
        replies = every_get(app, client, real)
        for url in ("/api/v1/wishlist", f"/api/v1/wishlist?user={account.user_id}"):
            replies[url] = client.get(url).text
        replies["/api/v1/titles?wishlist=any&q=wanted"] = client.get(
            "/api/v1/titles?wishlist=any&q=wanted"
        ).text
        body = {"version": 9, "changes": {"priority": 1}}
        for url in ("/api/v1/copies?location_id=none", "/api/v1/bin"):
            replies[url] = client.get(url).text
        replies["stale"] = client.patch(f"/api/v1/wishlist/{entry['id']}", json=body).text
        return replies

    before = seen()
    assert "stale_version" in before["stale"]
    assert other.client.put(f"/api/v1/wishlist/{entry['id']}/mark").status_code == 204
    after = seen()
    assert after == before
    assert not [url for url, text in after.items() if "marked" in text]
    assert other.user_id in other.client.get(f"/api/v1/wishlist?user={account.user_id}").text
    assert '"marked_by"' in other.client.get(f"/api/v1/wishlist?user={account.user_id}").text


def test_no_answer_tells_the_owner_of_a_mark(
    client: TestClient, account: Account, other: Other
) -> None:
    """The pages that cover every type, and a type's own."""
    add(client, record_body("Held Too"))
    title = add(client, record_body("Wanted Thing", copies=[], wishlist={"priority": 2}))
    entry = client.get(f"/api/v1/titles/{title['id']}").json()["wishlist"][0]
    urls = (
        "/api/v1/home",
        "/api/v1/search?q=wanted",
        "/api/v1/search?q=held",
        "/api/v1/recent?category=vinyl",
        "/api/v1/titles?wishlist=any",
        "/api/v1/wishlist",
    )
    before = [client.get(url).content for url in urls]
    assert other.client.put(f"/api/v1/wishlist/{entry['id']}/mark").status_code == 204
    assert [client.get(url).content for url in urls] == before
