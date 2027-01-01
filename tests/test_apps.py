"""What a program reads and records with an app key."""

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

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
