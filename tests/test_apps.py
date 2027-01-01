"""What a program reads and records with an app key."""

import sqlite3
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import store
from bowershelf.bin import purge
from bowershelf.security import app_keys
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import PASSPHRASE, Account, FakeClock
from tests.records import add, copy, record_body
from tests.test_app_keys import BOTH, REACHED, bearing, code, filled, key_for
from tests.test_photos import picture, upload
from tests.test_wishlist import Other, other, wanted

__all__ = ["other"]


@dataclass
class Program:
    """Another program: no cookie, and a key."""

    client: TestClient
    key: str

    def read(self, path: str, status: int = 200) -> Any:
        response = self.client.get(f"/api/v1/app/{path}")
        assert response.status_code == status, response.text
        return response.json()


@pytest.fixture
def program(app: FastAPI, account: Account) -> Iterator[Program]:
    key = key_for(app, account.user_id)
    with TestClient(app, headers=bearing(key)) as client:
        yield Program(client, key)


def board(client: TestClient, name: str = "Invented Game", **fields: Any) -> dict[str, Any]:
    body = {"category": "board_game", "details": {}, "barcodes": [], "copies": [copy()]}
    return add(client, record_body(name, **{**body, **fields}))


def sign_in(client: TestClient) -> None:
    """A month without a visit ends the session."""
    again = {"username": "first", "password": PASSPHRASE}
    assert client.post("/api/v1/session", json=again).status_code == 200


def month_on(app: FastAPI, client: TestClient, clock: FakeClock) -> int:
    clock.advance(days=31)
    removed = purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    sign_in(client)
    return removed


def stored_cover(app: FastAPI, clock: FakeClock, user_id: str, title_id: str) -> str:
    """A vendor's picture, as a look-up would have stored it."""
    cover_id = str(uuid4())
    user = SignedInUser(user_id, "first", "First", True, 1, "")
    for size in ("large", "small"):
        path = app.state.covers.files.path(cover_id, size)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"{size} picture".encode())
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), app.state.registry)
        record = {**writer.fresh(cover_id), "title_id": title_id, "source": "bgg", "ref": "1"}
        writer.create("cover", {**record, "width": 2, "height": 3})
    return cover_id


def delete(client: TestClient, path: str, version: int = 1) -> str:
    response = client.delete(f"/api/v1/{path}?version={version}")
    assert response.status_code == 204, response.text
    return str(response.headers["X-BowerShelf-Deletion-Id"])


def games_by_name(program: Program) -> dict[str, dict[str, Any]]:
    return {item["name"]: item for item in program.read("games")["items"]}


def test_a_game_has_these_fields_and_no_others(
    client: TestClient, account: Account, other: Other, program: Program
) -> None:
    location = client.post("/api/v1/locations", json={"name": "SECRET-SHELF"}).json()
    details = {
        "bgg_id": 13,
        "expansion_of": "Base Game",
        "min_players": 3,
        "max_players": 4,
        "play_time": 90,
        "designers": ["SECRET-DESIGNER"],
    }
    owned = copy(
        location_id=location["id"],
        price_cents=987654,
        bought_from="SECRET-SHOP",
        notes="SECRET-NOTE",
    )
    title = board(client, "Invented Game", year=1995, details=details, copies=[owned])
    photo = upload(client, title["copies"][0]["id"], picture()).json()
    wish = other.client.post(
        "/api/v1/wishlist", json={"title_id": title["id"], "notes": "SECRET-WISH"}
    ).json()
    assert client.put(f"/api/v1/wishlist/{wish['id']}/mark").status_code < 300
    rated = client.put(f"/api/v1/titles/{title['id']}/rating", json={"version": 0, "half_stars": 9})
    assert rated.status_code < 300, rated.text
    response = program.client.get("/api/v1/app/games")
    assert response.json()["items"] == [
        {
            "id": title["id"],
            "name": "Invented Game",
            "year": 1995,
            "version": response.json()["items"][0]["version"],
            "bgg_id": 13,
            "expansion_of": "Base Game",
            "min_players": 3,
            "max_players": 4,
            "play_time": 90,
            "owned": "now",
            "cover": None,
        }
    ]
    for hidden in ("SECRET", "987654", location["id"], photo["id"], wish["id"]):
        assert hidden not in response.text, hidden


def test_only_board_games_that_were_ever_owned(
    client: TestClient, account: Account, program: Program
) -> None:
    add(client, record_body("A Record"))
    title = wanted(client, "Only Wanted")
    assert program.read("games")["items"] == []
    body = record_body(
        "Wanted Game", category="board_game", details={}, copies=[], wishlist={}, barcodes=[]
    )
    game = add(client, body)
    assert program.read("games")["items"] == []
    made = client.post("/api/v1/copies", json={"title_id": game["id"], **copy()})
    assert made.status_code == 201, made.text
    assert list(games_by_name(program)) == ["Wanted Game"]
    assert title["id"] not in program.client.get("/api/v1/app/games").text


def test_owned_now_and_before(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, program: Program
) -> None:
    title = board(client)
    client.post("/api/v1/wishlist", json={"title_id": title["id"]})
    assert games_by_name(program)["Invented Game"]["owned"] == "now"
    delete(client, f"copies/{title['copies'][0]['id']}")
    assert games_by_name(program)["Invented Game"]["owned"] == "before"
    assert month_on(app, client, clock) == 1
    assert games_by_name(program)["Invented Game"]["owned"] == "before"


def test_only_what_changed(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, program: Program
) -> None:
    title = board(client)
    # A title keeps a copy or a place on a list, so that the copy can be deleted.
    assert client.post("/api/v1/wishlist", json={"title_id": title["id"]}).is_success
    record = add(client, record_body("A Record"))
    first = program.read("games")
    since = first["next"]

    def changed() -> tuple[list[dict[str, Any]], list[str]]:
        nonlocal since
        reply = program.read(f"games?since={since}")
        since = reply["next"]
        assert reply["has_more"] is False
        return reply["items"], reply["deleted"]

    def one() -> dict[str, Any]:
        (item,), deleted = changed()
        assert (item["id"], deleted) == (title["id"], [])
        return item

    assert program.read(f"games?since={since}") == {
        "items": [],
        "deleted": [],
        "next": since,
        "has_more": False,
    }
    path = f"/api/v1/titles/{title['id']}"
    renamed = client.patch(path, json={"version": 1, "changes": {"name": "New Name"}})
    assert renamed.status_code == 200, renamed.text
    assert one()["name"] == "New Name"
    copy_id = title["copies"][0]["id"]
    deletion = delete(client, f"copies/{copy_id}")
    assert one()["owned"] == "before"
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert one()["owned"] == "now"
    cover_id = stored_cover(app, clock, account.user_id, title["id"])
    assert one()["cover"] == cover_id
    assert client.delete(f"/api/v1/covers/{cover_id}").status_code == 204
    assert one()["cover"] is None

    priced = client.patch(
        f"/api/v1/copies/{copy_id}", json={"version": 3, "changes": {"price_cents": 5}}
    )
    assert priced.status_code == 200, priced.text
    assert client.post("/api/v1/plays", json={"title_id": title["id"]}).status_code == 201
    assert changed() == ([], [])

    version = client.get(path).json()["version"]
    deletion = delete(client, f"titles/{title['id']}", version)
    delete(client, f"titles/{record['id']}")
    assert changed() == ([], [title["id"]])
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    assert one()["name"] == "New Name"
    delete(client, f"titles/{title['id']}", client.get(path).json()["version"])
    assert changed() == ([], [title["id"]])
    month_on(app, client, clock)
    assert changed() == ([], [])
    # Purged, it is still named to a program that starts from the beginning.
    assert program.read("games")["deleted"] == [title["id"]]


def test_pages_miss_nothing_while_things_change(
    client: TestClient, account: Account, program: Program
) -> None:
    titles = [board(client, f"Game {number:02}") for number in range(25)]
    held: dict[str, str] = {}
    since, has_more, turn = "0", True, 0
    while has_more:
        reply = program.read(f"games?since={since}&limit=4")
        assert len(reply["items"]) + len(reply["deleted"]) <= 4
        held.update({item["id"]: item["name"] for item in reply["items"]})
        for title_id in reply["deleted"]:
            held.pop(title_id, None)
        since, has_more = reply["next"], reply["has_more"]
        turn += 1
        if turn == 2:
            changes = {"version": 1, "changes": {"name": "Renamed"}}
            assert client.patch(f"/api/v1/titles/{titles[0]['id']}", json=changes).is_success
        elif turn == 3:
            board(client, "Added")
        elif turn == 4:
            delete(client, f"titles/{titles[1]['id']}")
    server = {item["id"]: item["name"] for item in program.read("games?limit=500")["items"]}
    assert held == server and len(held) == 25


def test_cursors(app: FastAPI, client: TestClient, account: Account, program: Program) -> None:
    board(client)
    for path in ("games", "people"):
        since = program.read(path)["next"]
        assert code(program.client.get(f"/api/v1/app/{path}?since=nonsense")) == "bad_cursor"
        assert program.client.get(f"/api/v1/app/{path}?limit=501").status_code == 422
        with app.state.database.write() as connection:
            connection.execute(
                "UPDATE meta SET value = lower(hex(randomblob(16))) WHERE key = 'feed_id'"
            )
        response = program.client.get(f"/api/v1/app/{path}?since={since}")
        assert (response.status_code, code(response)) == (410, "resync_required")


def test_people_have_two_fields(client: TestClient, account: Account, program: Program) -> None:
    first = program.read("people")
    assert first["items"] == [{"id": account.user_id, "display_name": "First"}]
    assert (first["deleted"], first["has_more"]) == ([], False)
    body = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    second = client.post("/api/v1/users", json=body).json()
    later = program.read(f"people?since={first['next']}")
    assert later["items"] == [{"id": second["id"], "display_name": "Second"}]
    page = program.read("people?limit=1")
    assert (len(page["items"]), page["has_more"]) == (1, True)


def test_a_photo_is_never_given(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, program: Program
) -> None:
    title = board(client)
    photo = upload(client, title["copies"][0]["id"], picture()).json()
    chosen = {"version": 1, "changes": {"cover_photo_id": photo["id"]}}
    assert client.patch(f"/api/v1/titles/{title['id']}", json=chosen).is_success
    assert games_by_name(program)["Invented Game"]["cover"] is None
    assert program.client.get(f"/api/v1/app/covers/{photo['id']}").status_code == 404
    cover_id = stored_cover(app, clock, account.user_id, title["id"])
    assert games_by_name(program)["Invented Game"]["cover"] == cover_id
    shown = program.client.get(f"/api/v1/app/covers/{cover_id}")
    assert (shown.status_code, shown.content) == (200, b"small picture")
    assert shown.headers["Content-Type"] == "image/jpeg"
    assert "immutable" in shown.headers["Cache-Control"]

    record = add(client, record_body("A Record"))
    of_record = stored_cover(app, clock, account.user_id, record["id"])
    body = record_body("Wish", category="board_game", details={}, copies=[], wishlist={})
    of_wish = stored_cover(app, clock, account.user_id, add(client, {**body, "barcodes": []})["id"])
    for hidden in (of_record, of_wish, str(uuid4())):
        assert program.client.get(f"/api/v1/app/covers/{hidden}").status_code == 404
    delete(client, f"titles/{title['id']}", 2)
    assert program.client.get(f"/api/v1/app/covers/{cover_id}").status_code == 404


def test_each_permission_opens_only_its_own(
    app: FastAPI, client: TestClient, account: Account
) -> None:
    keys = {name: key_for(app, account.user_id, (name,), name) for name in BOTH}
    with TestClient(app) as program:
        for method, path in sorted(REACHED):
            wrong: app_keys.Permission = "read" if "/plays" in path else "record"
            response = program.request(method, filled(path), headers=bearing(keys[wrong]))
            assert (response.status_code, code(response)) == (403, "key_may_not"), (method, path)


def test_only_a_key_can_ask(client: TestClient, account: Account) -> None:
    for path in ("games", "people", f"covers/{uuid4()}"):
        response = client.get(f"/api/v1/app/{path}")
        assert (response.status_code, code(response)) == (401, "key_required"), path
        assert response.headers["WWW-Authenticate"] == "Bearer"


# Recording


def send(program: Program, plays: list[dict[str, Any]], status: int = 200) -> Any:
    response = program.client.post("/api/v1/app/plays/batch", json={"plays": plays})
    assert response.status_code == status, response.text
    return response.json()["results"] if status == 200 else None


def one_play(title: dict[str, Any], person: str, **fields: Any) -> dict[str, Any]:
    return {"id": str(uuid4()), "title_id": title["id"], "user_ids": [person], **fields}


def record(program: Program, body: dict[str, Any], status: int = 201) -> Any:
    response = program.client.post("/api/v1/app/plays", json=body)
    assert response.status_code == status, response.text
    return response.json()


def count(app: FastAPI, sql: str) -> int:
    with app.state.database.read() as connection:
        found: int = connection.execute(sql).fetchone()[0]
    return found


def every_play(program: Program) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    while True:
        page = program.read(f"plays?limit=200&offset={len(found)}")
        found += page["items"]
        if len(found) >= page["total"]:
            return found


def test_1000_plays_with_half_the_replies_lost(
    client: TestClient, app: FastAPI, account: Account, other: Other, program: Program
) -> None:
    games = [board(client, f"Game {number}")["id"] for number in range(3)]
    people = [account.user_id, other.user_id]
    plays = [
        {
            "id": str(uuid4()),
            "title_id": games[n % 3],
            "played_on": (date(2024, 1, 1) + timedelta(days=n % 700)).isoformat(),
            "user_ids": [people[n % 2]],
        }
        for n in range(1000)
    ]
    batches = [plays[n : n + 100] for n in range(0, 1000, 100)]
    waiting, sent, lost = deque(batches), 0, 0
    while waiting:
        batch = waiting.popleft()
        answers = send(program, batch)  # the server has done its work
        assert {answer["status"] for answer in answers} <= {"added", "already"}
        sent += 1
        if sent % 2:  # and this reply never arrives
            lost += 1
            waiting.append(batch)
    assert lost * 2 >= sent
    again = {answer["status"] for batch in batches for answer in send(program, batch)}
    assert again == {"already"}

    wanted_plays = {
        play["id"]: (play["title_id"], play["played_on"], play["user_ids"]) for play in plays
    }
    listed = every_play(program)
    assert len(listed) == 1000
    assert {
        play["id"]: (play["title_id"], play["played_on"], play["user_ids"]) for play in listed
    } == wanted_plays
    created = "SELECT COUNT(*) FROM history WHERE entity_type = 'play' AND action = 'create'"
    assert count(app, created) == 1000
    fed, since, has_more = [], "0", True
    while has_more:
        page = client.get(f"/api/v1/sync?since={since}&limit=500").json()
        fed += [item["id"] for item in page["changes"] if item["type"] == "play"]
        since, has_more = page["next"], page["has_more"]
    assert sorted(fed) == sorted(wanted_plays)


def test_one_play_at_a_time_is_safe_to_send_again(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock, program: Program
) -> None:
    title = board(client)
    body = one_play(title, account.user_id)
    made = record(program, body)
    assert made == {
        "status": "added",
        "play": {
            "id": body["id"],
            "title_id": title["id"],
            "played_on": "2026-01-01",
            "user_ids": [account.user_id],
            "version": 1,
            "app": "Tiebreaker",
            "mine": True,
        },
    }
    assert record(program, body, 200) == {**made, "status": "already"}
    assert program.client.delete(f"/api/v1/app/plays/{body['id']}?version=1").status_code == 204
    assert record(program, body, 200) == {"status": "already", "play": None}
    assert month_on(app, client, clock) == 1
    assert record(program, body, 200) == {"status": "already", "play": None}
    assert count(app, "SELECT COUNT(*) FROM plays") == 0


def test_the_rules_are_those_of_additions(
    client: TestClient, account: Account, program: Program
) -> None:
    title = board(client)
    gone = board(client, "Deleted")
    delete(client, f"titles/{gone['id']}")
    sold = board(client, "Sold")
    assert client.post("/api/v1/wishlist", json={"title_id": sold["id"]}).is_success
    delete(client, f"copies/{sold['copies'][0]['id']}")
    expansion = board(client, "Expansion", details={"expansion_of": "Invented Game"})
    unowned = add(
        client,
        record_body("Wish", category="board_game", details={}, copies=[], wishlist={}, barcodes=[]),
    )
    vinyl_record = add(client, record_body("A Record"))
    me = account.user_id
    cases: list[tuple[dict[str, Any], str | None]] = [
        (one_play(unowned, me), "not_owned"),
        (one_play(gone, me), "not_found"),
        (one_play(vinyl_record, me), "not_a_board_game"),
        (one_play(title, me, played_on="yesterday"), "bad_date"),
        (one_play(title, me, played_on="2026-01-03"), "future_date"),
        ({**one_play(title, me), "user_ids": []}, "nobody"),
        (one_play(title, str(uuid4())), "unknown_person"),
        ({"id": str(uuid4()), "title_id": title["id"]}, "invalid"),
        (one_play(title, me, notes="x"), "invalid"),
        (one_play(title, me), None),
        (one_play(expansion, me), None),
        (one_play(sold, me), None),
    ]
    results = send(program, [body for body, _ in cases])
    assert [result["code"] for result in results] == [wanted_code for _, wanted_code in cases]
    assert [result["status"] for result in results] == [
        "added" if wanted_code is None else "refused" for _, wanted_code in cases
    ]
    for body, wanted_code in cases:
        response = program.client.post("/api/v1/app/plays", json=body)
        if wanted_code is None:
            assert (response.status_code, response.json()["status"]) == (200, "already")
        elif wanted_code == "invalid":
            assert response.status_code == 422, body
        else:
            assert code(response) == wanted_code, body
    # The same rules for one sent alone first.
    assert record(program, one_play(sold, me))["status"] == "added"

    # An id a person used is there already.
    person = str(uuid4())
    queued_by_person = {"id": person, "title_id": title["id"]}
    assert client.post("/api/v1/plays", json=queued_by_person).status_code == 201
    (answer,) = send(program, [one_play(title, me, id=person)])
    assert answer["status"] == "already"
    twice = one_play(title, me)
    assert [result["status"] for result in send(program, [twice, twice])] == ["added", "already"]
    send(program, [], 422)
    send(program, [one_play(title, me) for _ in range(101)], 422)


def test_one_that_fails_stops_no_other(
    client: TestClient,
    app: FastAPI,
    account: Account,
    program: Program,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title = board(client)
    plays = [one_play(title, account.user_id) for _ in range(5)]
    real = store.set_app_key

    def broken(connection: sqlite3.Connection, play_id: str, key_id: str) -> None:
        if play_id == plays[2]["id"]:
            raise sqlite3.OperationalError("disk")
        real(connection, play_id, key_id)

    monkeypatch.setattr(store, "set_app_key", broken)
    results = send(program, plays)
    assert [result["status"] for result in results] == [
        "added",
        "added",
        "failed",
        "added",
        "added",
    ]
    assert plays[2]["id"] not in [play["id"] for play in every_play(program)]
    assert count(app, "SELECT COUNT(*) FROM plays") == 4
    monkeypatch.setattr(store, "set_app_key", real)
    assert [result["status"] for result in send(program, plays)] == [
        "already",
        "already",
        "added",
        "already",
        "already",
    ]


def test_a_play_for_any_of_the_people(
    client: TestClient, account: Account, other: Other, program: Program
) -> None:
    title = board(client)
    alone = record(program, one_play(title, other.user_id))["play"]
    assert alone["user_ids"] == [other.user_id]
    body = one_play(title, other.user_id)
    body["user_ids"].append(account.user_id)
    assert record(program, body)["play"]["user_ids"] == sorted(body["user_ids"])


def test_only_its_own_plays(
    client: TestClient, app: FastAPI, account: Account, program: Program
) -> None:
    title = board(client)
    persons = client.post("/api/v1/plays", json={"title_id": title["id"]}).json()
    with TestClient(app, headers=bearing(key_for(app, account.user_id, BOTH, "Other"))) as second:
        theirs = record(Program(second, ""), one_play(title, account.user_id))["play"]
    change = {"played_on": "2025-12-30"}
    for someones in (persons["id"], theirs["id"]):
        path = f"/api/v1/app/plays/{someones}"
        for version in (1, 7):
            for response in (
                program.client.patch(path, json={"version": version, "changes": change}),
                program.client.delete(f"{path}?version={version}"),
            ):
                assert (response.status_code, code(response)) == (403, "not_your_play")
                assert set(response.json()["detail"]) == {"code", "message"}
    assert count(app, "SELECT COUNT(*) FROM plays WHERE version = 1") == 2

    mine = record(program, one_play(title, account.user_id))["play"]
    path = f"/api/v1/app/plays/{mine['id']}"
    saved = program.client.patch(path, json={"version": 1, "changes": change})
    assert saved.status_code == 200, saved.text
    assert saved.json() == {**mine, "version": 2, "played_on": "2025-12-30"}
    stale = program.client.patch(path, json={"version": 1, "changes": change})
    assert (stale.status_code, code(stale)) == (409, "stale_version")
    gone = program.client.delete(f"{path}?version=2")
    assert gone.status_code == 204
    deletion = gone.headers["X-BowerShelf-Deletion-Id"]
    assert deletion in client.get("/api/v1/bin").text
    assert client.post(f"/api/v1/bin/{deletion}/restore").status_code == 200
    again = program.client.patch(path, json={"version": 4, "changes": {"played_on": "2025-12-29"}})
    assert again.status_code == 200, again.text
    assert code(program.client.delete(f"/api/v1/app/plays/{uuid4()}?version=1")) == "not_found"
    of_record = add(client, record_body("A Record"))
    played = client.post("/api/v1/plays", json={"title_id": of_record["id"]}).json()
    assert code(program.client.delete(f"/api/v1/app/plays/{played['id']}?version=1")) == "not_found"


def test_a_person_may_change_an_apps_play(
    client: TestClient, account: Account, program: Program
) -> None:
    title = board(client)
    mine = record(program, one_play(title, account.user_id))["play"]
    path = f"/api/v1/plays/{mine['id']}"
    saved = client.patch(path, json={"version": 1, "changes": {"played_on": "2025-01-01"}})
    assert saved.json()["app"] == "Tiebreaker"
    history = client.get(f"/api/v1/history/play/{mine['id']}").json()
    assert [(entry["user_id"], entry["app"]) for entry in history] == [
        (account.user_id, None),
        (account.user_id, "Tiebreaker"),
    ]
    changes = {"version": 2, "changes": {"played_on": "2025-01-02"}}
    assert program.client.patch(f"/api/v1/app/plays/{mine['id']}", json=changes).is_success


def test_where_a_play_came_from_is_said_by_name(
    client: TestClient, app: FastAPI, account: Account, program: Program
) -> None:
    title = board(client)
    mine = record(program, one_play(title, account.user_id))["play"]
    with app.state.database.read() as connection:
        key_id = connection.execute("SELECT id FROM app_keys").fetchone()[0]
    replies = [
        client.get("/api/v1/plays"),
        client.get(f"/api/v1/titles/{title['id']}"),
        client.get("/api/v1/sync?limit=500"),
        program.client.get("/api/v1/app/plays"),
    ]
    path = f"/api/v1/app/plays/{mine['id']}"
    changes = {"version": 1, "changes": {"played_on": "2025-01-01"}}
    assert program.client.patch(path, json=changes).is_success
    assert program.client.delete(f"{path}?version=2").status_code == 204
    history = client.get(f"/api/v1/history/play/{mine['id']}")
    assert [(entry["action"], entry["app"]) for entry in history.json()] == [
        ("delete", "Tiebreaker"),
        ("update", "Tiebreaker"),
        ("create", "Tiebreaker"),
    ]
    for reply in (*replies, history):
        assert "Tiebreaker" in reply.text, reply.url
        assert key_id not in reply.text, reply.url


def test_revoking_leaves_the_plays(
    client: TestClient, app: FastAPI, account: Account, program: Program
) -> None:
    title = board(client)
    mine = record(program, one_play(title, account.user_id))["play"]
    before = client.get("/api/v1/plays").json()
    (item,) = client.get("/api/v1/keys").json()["items"]
    assert client.delete(f"/api/v1/keys/{item['id']}").status_code == 204
    assert client.get("/api/v1/plays").json() == before
    with TestClient(app, headers=bearing(key_for(app, account.user_id))) as again:
        response = again.delete(f"/api/v1/app/plays/{mine['id']}?version=1")
        assert (response.status_code, code(response)) == (403, "not_your_play")
        (listed,) = again.get("/api/v1/app/plays").json()["items"]
        assert (listed["app"], listed["mine"]) == ("Tiebreaker", False)


def test_the_list_holds_board_games_only(
    client: TestClient, account: Account, program: Program
) -> None:
    title = board(client)
    record_title = add(client, record_body("A Record"))
    client.post("/api/v1/plays", json={"title_id": record_title["id"]})
    mine = record(program, one_play(title, account.user_id))["play"]
    assert program.read("plays") == {"items": [mine], "total": 1}
    assert program.read(f"plays?title_id={title['id']}")["total"] == 1
    program.read(f"plays?title_id={record_title['id']}", 404)
    program.read(f"plays?title_id={uuid4()}", 404)
