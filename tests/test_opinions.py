"""Ratings and statuses: each person's own, seen by both."""

from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from tests.conftest import Account, FakeClock
from tests.records import add, copy, record_body
from tests.test_wishlist import Other, code, other

__all__ = ["other"]

_TYPES: dict[str, dict[str, Any]] = {
    "vinyl": {"artists": ["Artist One"]},
    "cd": {"artists": ["Artist One"]},
    "book": {"authors": ["Writer One"]},
    "video_game": {"platform": "Console One"},
    "board_game": {},
    "magic": {"set_code": "inv", "collector_number": "1"},
}


def title_of(client: TestClient, category: str = "video_game") -> dict[str, Any]:
    details = {"finish": "foil"} if category == "magic" else {}
    body = record_body(category=category, details=_TYPES[category], copies=[copy(details=details)])
    return add(client, body)


def put(client: TestClient, title: dict[str, Any], what: str, **body: Any) -> Any:
    return client.put(f"/api/v1/titles/{title['id']}/{what}", json=body)


def rate(client: TestClient, title: dict[str, Any], version: int, half_stars: int | None) -> Any:
    response = put(client, title, "rating", version=version, half_stars=half_stars)
    assert response.status_code == 200, response.text
    return response.json()


def say(client: TestClient, title: dict[str, Any], version: int, status: str | None) -> Any:
    response = put(client, title, "status", version=version, status=status)
    assert response.status_code == 200, response.text
    return response.json()


def view(client: TestClient, title: dict[str, Any]) -> Any:
    return client.get(f"/api/v1/titles/{title['id']}").json()


def test_every_type_can_be_rated(client: TestClient, account: Account) -> None:
    for category in _TYPES:
        title = title_of(client, category)
        made = rate(client, title, 0, 7)
        assert (made["half_stars"], made["user_id"], made["version"]) == (7, account.user_id, 1)
        assert view(client, title)["ratings"] == [made]


def test_a_type_this_server_does_not_know_can_be_rated(
    client: TestClient, account: Account
) -> None:
    title = title_of(client)
    with client.app.state.database.write() as connection:  # type: ignore[attr-defined]
        connection.execute("UPDATE titles SET category = 'gone' WHERE id = ?", (title["id"],))
    assert rate(client, title, 0, 1)["half_stars"] == 1
    refused = put(client, title, "status", version=0, status="active")
    assert code(refused, 422) == "no_statuses"


def test_half_a_star_to_five(client: TestClient, account: Account) -> None:
    title = title_of(client)
    for wrong in (0, 11, 2.5):
        assert put(client, title, "rating", version=0, half_stars=wrong).status_code == 422
    assert rate(client, title, 0, 10)["half_stars"] == 10


def test_both_see_both_and_each_changes_only_their_own(
    client: TestClient, account: Account, other: Other
) -> None:
    title = title_of(client)
    mine = rate(client, title, 0, 4)
    theirs = rate(other.client, title, 0, 9)
    assert theirs["user_id"] == other.user_id
    for who in (client, other.client):
        assert view(who, title)["ratings"] == sorted([mine, theirs], key=lambda r: r["user_id"])
    say(client, title, 0, "finished")
    say(other.client, title, 0, "active")
    listed = client.get("/api/v1/titles").json()["items"][0]["summary"]
    both = sorted(
        [
            {"user_id": account.user_id, "half_stars": 4},
            {"user_id": other.user_id, "half_stars": 9},
        ],
        key=lambda item: str(item["user_id"]),
    )
    assert listed["ratings"] == both
    assert {item["status"] for item in listed["statuses"]} == {"finished", "active"}


def test_taking_back(client: TestClient, account: Account) -> None:
    title = title_of(client)
    rate(client, title, 0, 4)
    gone = rate(client, title, 1, None)
    assert (gone["half_stars"], gone["version"]) == (None, 2)
    assert view(client, title)["ratings"] == [gone]
    say(client, title, 0, "shelved")
    assert say(client, title, 1, None)["status"] is None
    summary = client.get("/api/v1/titles").json()["items"][0]["summary"]
    assert (summary["ratings"], summary["statuses"]) == ([], [])
    assert rate(client, title, 2, 6)["version"] == 3


def test_clearing_what_was_never_rated_writes_nothing(client: TestClient, account: Account) -> None:
    title = title_of(client)
    assert rate(client, title, 0, None)["version"] == 0
    assert view(client, title)["ratings"] == []


def test_a_stale_save_is_refused_and_a_lost_reply_can_be_sent_again(
    client: TestClient, account: Account
) -> None:
    title = title_of(client)
    first = rate(client, title, 0, 4)
    assert rate(client, title, 0, 4) == first  # the reply was lost
    response = put(client, title, "rating", version=0, half_stars=5)
    assert code(response, 409) == "stale_version"
    assert response.json()["detail"]["current"] == first
    assert rate(client, title, 1, 4) == first  # the same, seen: nothing written
    said = say(client, title, 0, "active")
    assert say(client, title, 0, "active") == said
    assert code(put(client, title, "status", version=0, status="finished"), 409) == "stale_version"


def test_said_again_is_said_now(client: TestClient, account: Account, clock: FakeClock) -> None:
    title = title_of(client)
    first = say(client, title, 0, "backlog")
    clock.advance(days=1)
    again = say(client, title, 1, "backlog")
    assert (again["version"], again["status"]) == (2, "backlog")
    assert again["set_at"] > first["set_at"]


def test_unknown_words_and_types_without_statuses(client: TestClient, account: Account) -> None:
    title = title_of(client)
    assert code(put(client, title, "status", version=0, status="none"), 422) == "unknown_status"
    record = title_of(client, "vinyl")
    assert code(put(client, record, "status", version=0, status="active"), 422) == "no_statuses"
    missing = {"id": str(uuid4())}
    assert code(put(client, missing, "rating", version=0, half_stars=2), 404) == "not_found"


def test_nobody_has_a_status_until_it_is_set(
    client: TestClient, account: Account, other: Other
) -> None:
    title = title_of(client)
    assert view(client, title)["statuses"] == []
    say(client, title, 0, "active")
    assert [item["user_id"] for item in view(other.client, title)["statuses"]] == [account.user_id]
