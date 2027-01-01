"""Plays: a date, the people who took part and a title."""

from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.bin import purge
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
from tests.records import add, copy, record_body
from tests.test_wishlist import Other, code, other, wanted

__all__ = ["other"]


def game(client: TestClient, name: str = "Invented Game", **details: Any) -> dict[str, Any]:
    body = record_body(name, category="board_game", details=details, copies=[copy()], barcodes=[])
    return add(client, body)


def play(client: TestClient, title: dict[str, Any], status: int = 201, **body: Any) -> Any:
    response = client.post("/api/v1/plays", json={"title_id": title["id"], **body})
    assert response.status_code == status, response.text
    return response.json()


def refused(client: TestClient, title: dict[str, Any], status: int = 422, **body: Any) -> str:
    return code(client.post("/api/v1/plays", json={"title_id": title["id"], **body}), status)


def queued(client: TestClient, user_id: str, record_id: str, **data: Any) -> dict[str, Any]:
    entry = {"type": "play", "id": record_id, "data": data}
    response = client.post("/api/v1/sync/additions", json={"user_id": user_id, "entries": [entry]})
    assert response.status_code == 200, response.text
    (result,) = response.json()["results"]
    found: dict[str, Any] = result
    return found


def plays_of(client: TestClient, title: dict[str, Any]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get(f"/api/v1/titles/{title['id']}").json()["plays"]
    return found


def test_one_tap_is_today_for_the_person_signed_in(
    client: TestClient, account: Account, clock: FakeClock
) -> None:
    title = game(client)
    made = play(client, title)
    assert (made["played_on"], made["user_ids"]) == ("2026-01-01", [account.user_id])
    assert plays_of(client, title) == [made]


def test_today_is_the_day_in_the_servers_time_zone(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors
) -> None:
    settings = Settings(config_dir=tmp_path, time_zone="Pacific/Auckland")
    app = create_app(
        settings, clock=clock, hasher=cheap_hasher(), transport=vendors, background=False
    )
    with make_client(app) as client:
        claim(client, app)
        assert play(client, game(client))["played_on"] == "2026-01-02"  # 01:00 there


def test_both_people_and_the_newest_first(
    client: TestClient, account: Account, other: Other
) -> None:
    title = game(client)
    old = play(client, title, played_on="2025-03-04")
    both = play(client, title, user_ids=[other.user_id, account.user_id, other.user_id])
    assert both["user_ids"] == sorted([account.user_id, other.user_id])
    assert plays_of(other.client, title) == [both, old]
    listed = client.get("/api/v1/plays?limit=1").json()
    assert (listed["total"], listed["items"]) == (2, [both])
    of_title = client.get(f"/api/v1/plays?title_id={title['id']}&offset=1").json()
    assert of_title["items"] == [old]


def test_what_is_refused(client: TestClient, account: Account, clock: FakeClock) -> None:
    title = game(client)
    for text in ("2026-02-30", "20260101", "1899-12-31", "yesterday"):
        assert refused(client, title, played_on=text) == "bad_date", text
    assert refused(client, title, user_ids=[]) == "nobody"
    assert refused(client, title, user_ids=[str(uuid4())]) == "unknown_person"
    assert plays_of(client, title) == []
    assert client.get("/api/v1/plays").json()["total"] == 0


def test_no_later_than_today_anywhere(
    client: TestClient, account: Account, clock: FakeClock
) -> None:
    title = game(client)
    # 12:00 UTC on 1 January: at UTC+14 it is the 2nd already.
    assert play(client, title, played_on="2026-01-02")["played_on"] == "2026-01-02"
    assert refused(client, title, played_on="2026-01-03") == "future_date"


def test_types_without_plays(client: TestClient, account: Account) -> None:
    card = add(
        client,
        record_body(
            category="magic",
            details={"set_code": "inv", "collector_number": "1"},
            copies=[copy(details={"finish": "foil"})],
        ),
    )
    assert refused(client, card) == "no_plays"


def test_a_wanted_title_cannot_be_played(client: TestClient, account: Account) -> None:
    title = wanted(client)
    assert refused(client, title, 409) == "not_owned"
    result = queued(client, account.user_id, str(uuid4()), title_id=title["id"])
    assert (result["status"], result["code"]) == ("refused", "not_owned")


def test_an_expansion_can_be_played(client: TestClient, account: Account) -> None:
    title = game(client, "Invented Expansion", expansion_of="Invented Game")
    assert play(client, title)["title_id"] == title["id"]


def test_a_queued_play_for_a_copy_deleted_since(client: TestClient, account: Account) -> None:
    title = game(client, "Wanted Too")
    client.post("/api/v1/wishlist", json={"title_id": title["id"]})
    assert client.delete(f"/api/v1/copies/{title['copies'][0]['id']}?version=1").status_code == 204
    assert refused(client, title, 409) == "not_owned"
    record = str(uuid4())
    result = queued(client, account.user_id, record, title_id=title["id"], played_on="2026-01-01")
    assert result["status"] == "added"


def test_the_same_play_sent_twice_is_one(
    client: TestClient, account: Account, other: Other
) -> None:
    title = game(client)
    record = str(uuid4())
    data = {"title_id": title["id"], "played_on": "2025-12-31", "user_ids": [other.user_id]}
    assert queued(client, account.user_id, record, **data)["status"] == "added"
    assert queued(client, account.user_id, record, **data)["status"] == "already"
    assert [item["id"] for item in plays_of(other.client, title)] == [record]
    # Deleted since, it does not come back.
    assert client.delete(f"/api/v1/plays/{record}?version=1").status_code == 204
    assert queued(client, account.user_id, record, **data)["status"] == "already"
    assert plays_of(client, title) == []


def test_a_queued_play_for_a_title_deleted_meanwhile(client: TestClient, account: Account) -> None:
    title = game(client)
    gone = client.delete(f"/api/v1/titles/{title['id']}?version=1")
    record = str(uuid4())
    data = {"title_id": title["id"], "played_on": "2026-01-01"}
    result = queued(client, account.user_id, record, **data)
    assert (result["status"], result["code"]) == ("refused", "not_found")
    deletion = gone.headers["X-BowerShelf-Deletion-Id"]
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert queued(client, account.user_id, record, **data)["status"] == "added"


def test_either_person_corrects_and_deletes(
    client: TestClient, account: Account, other: Other
) -> None:
    title = game(client)
    made = play(client, title)
    path = f"/api/v1/plays/{made['id']}"
    changes = {"played_on": "2025-12-30", "user_ids": [account.user_id, other.user_id]}
    saved = other.client.patch(path, json={"version": 1, "changes": changes})
    assert saved.status_code == 200, saved.text
    assert (saved.json()["version"], saved.json()["played_on"]) == (2, "2025-12-30")
    stale = client.patch(path, json={"version": 1, "changes": {"played_on": "2025-01-01"}})
    assert code(stale, 409) == "stale_version"
    nobody = client.patch(path, json={"version": 2, "changes": {"user_ids": []}})
    assert code(nobody, 422) == "nobody"
    ahead = client.patch(path, json={"version": 2, "changes": {"played_on": "2027-01-01"}})
    assert code(ahead, 422) == "future_date"
    assert code(other.client.delete(f"{path}?version=1"), 409) == "stale_version"
    deleted = other.client.delete(f"{path}?version=2")
    assert deleted.status_code == 204
    assert plays_of(client, title) == []
    deletion = deleted.headers["X-BowerShelf-Deletion-Id"]
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert len(plays_of(client, title)) == 1


def test_a_play_changes_no_status_and_a_status_no_play(
    client: TestClient, account: Account
) -> None:
    title = add(
        client,
        record_body(category="video_game", details={"platform": "Console One"}, copies=[copy()]),
    )
    said = client.put(
        f"/api/v1/titles/{title['id']}/status", json={"version": 0, "status": "backlog"}
    ).json()
    play(client, title)
    view = client.get(f"/api/v1/titles/{title['id']}").json()
    assert view["statuses"] == [said]
    finished = {"version": 1, "status": "finished"}
    assert client.put(f"/api/v1/titles/{title['id']}/status", json=finished).status_code == 200
    assert len(client.get(f"/api/v1/titles/{title['id']}").json()["plays"]) == 1


def test_a_persons_play_is_from_no_app(client: TestClient, account: Account) -> None:
    title = game(client)
    made = play(client, title)
    record = str(uuid4())
    assert queued(client, account.user_id, record, title_id=title["id"])["status"] == "added"
    assert [item["app"] for item in plays_of(client, title)] == [None, None]
    path = f"/api/v1/plays/{made['id']}"
    saved = client.patch(path, json={"version": 1, "changes": {"played_on": "2025-01-01"}})
    assert saved.json()["app"] is None
    gone = client.delete(f"{path}?version=2")
    deletion = gone.headers["X-BowerShelf-Deletion-Id"]
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert [item["app"] for item in plays_of(client, title)] == [None, None]
    history = client.get(f"/api/v1/history/play/{made['id']}").json()
    assert [entry["app"] for entry in history] == [None] * 4


def test_a_queued_play_after_the_copy_was_purged(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    title = game(client, "Wanted Too")
    client.post("/api/v1/wishlist", json={"title_id": title["id"]})
    assert client.delete(f"/api/v1/copies/{title['copies'][0]['id']}?version=1").status_code == 204
    clock.advance(days=31)
    assert purge(app.state.database, app.state.photos, app.state.covers.files, clock.now()) == 1
    # A month without a visit ends the session.
    again = {"username": "first", "password": PASSPHRASE}
    assert client.post("/api/v1/session", json=again).status_code == 200
    result = queued(client, account.user_id, str(uuid4()), title_id=title["id"])
    assert result["status"] == "added", result
