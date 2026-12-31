"""Which titles can be picked. The picking itself, and what was shown, are the page's."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Account
from tests.records import add, copy, record_body


def ids(*titles: dict[str, Any]) -> list[str]:
    return sorted(title["id"] for title in titles)


def pick(client: TestClient, category: str = "vinyl", **params: Any) -> dict[str, Any]:
    reply = client.get("/api/v1/pick/titles", params={"category": category, **params})
    assert reply.status_code == 200, reply.text
    result: dict[str, Any] = reply.json()
    # One date for each id, or null. What they say is in test_mine.
    assert len(result.pop("last_played")) == len(result["ids"])
    return result


def offers(client: TestClient, category: str = "vinyl") -> dict[str, Any]:
    reply = client.get("/api/v1/pick/offers", params={"category": category})
    assert reply.status_code == 200, reply.text
    result: dict[str, Any] = reply.json()
    return result


def game(
    client: TestClient, name: str, held: list[dict[str, Any]] | None = None, **details: Any
) -> Any:
    body = {"category": "board_game", "name": name, "details": details}
    return add(client, {**body, "copies": held or [copy()]})


def place(client: TestClient, name: str) -> str:
    reply = client.post("/api/v1/locations", json={"id": str(uuid4()), "name": name})
    assert reply.status_code == 201, reply.text
    return str(reply.json()["id"])


def test_only_owned_live_titles_once_each(client: TestClient, account: Account) -> None:
    one = add(client, record_body("One copy"))
    three = add(client, record_body("Three copies", copies=[copy(), copy(), copy()]))
    add(client, record_body("Wanted only", copies=[], wishlist={"priority": 2}))
    gone = add(client, record_body("Deleted"))
    assert client.delete(f"/api/v1/titles/{gone['id']}?version=1").status_code == 204
    add(client, record_body("Another type", category="cd"))
    assert pick(client) == {"ids": ids(one, three), "skipped": 0, "left_out": 0}


def test_owner_location_and_copy_filters_meet_in_one_copy(
    client: TestClient, account: Account
) -> None:
    shelf, attic = place(client, "Shelf"), place(client, "Attic")
    mine = account.user_id
    good = {"media_condition": "NM"}
    both = add(client, record_body("Both", copies=[copy(mine, location_id=shelf, details=good)]))
    split = [copy(mine, location_id=attic, details=good), copy(location_id=shelf)]
    add(client, record_body("Split", copies=split))
    found = pick(client, owner=mine, location_id=shelf, filter="media_condition:NM")
    assert found["ids"] == ids(both)
    assert len(pick(client, owner="shared")["ids"]) == 1


def test_search_and_filters_narrow(client: TestClient, account: Account) -> None:
    jazz = add(client, record_body("Blue Hour", details={"genres": ["Jazz"]}))
    add(client, record_body("Blue Noise", details={"genres": ["Rock"]}))
    add(client, record_body("Red Hour", details={"genres": ["Jazz"]}))
    assert pick(client, q="blue", filter="genre:Jazz")["ids"] == ids(jazz)
    assert pick(client, q="nothing")["ids"] == []


def test_what_was_skipped(client: TestClient, account: Account) -> None:
    whole = game(client, "Whole", min_players=2, max_players=4, play_time=30)
    game(client, "No most", min_players=2, play_time=30)
    game(client, "No time", min_players=2, max_players=4)
    assert pick(client, "board_game", filter=["players:3", "time:60"]) == {
        "ids": ids(whole),
        "skipped": 2,
        "left_out": 0,
    }
    assert pick(client, "board_game")["skipped"] == 0


def test_a_game_ruled_out_by_another_filter_is_not_skipped(
    client: TestClient, account: Account
) -> None:
    game(client, "Too long and no players", play_time=200)
    game(client, "Too few and no time", min_players=1, max_players=2)
    found = pick(client, "board_game", filter=["players:3", "time:60"])
    assert found == {"ids": [], "skipped": 0, "left_out": 0}


def test_expansions_are_left_out_and_counted(client: TestClient, account: Account) -> None:
    base = game(client, "Base", min_players=2, max_players=4)
    game(client, "More", min_players=2, max_players=4, expansion_of="Base")
    game(client, "Small more", min_players=2, max_players=2, expansion_of="Base")
    game(client, "Silent more", expansion_of="Base")
    assert pick(client, "board_game") == {"ids": ids(base), "skipped": 0, "left_out": 3}
    assert pick(client, "board_game", filter="players:3") == {
        "ids": ids(base),
        "skipped": 0,
        "left_out": 1,
    }


def test_offers_only_what_owned_titles_have(client: TestClient, account: Account) -> None:
    shelf, attic = place(client, "Shelf"), place(client, "Attic")
    mine = account.user_id
    rock = {"genres": ["Rock", "Dub"], "styles": ["Ska"]}
    add(client, record_body("Held", details=rock, copies=[copy(mine, location_id=shelf)]))
    wanted = record_body("Wanted", details={"genres": ["Polka"]}, copies=[])
    add(client, {**wanted, "wishlist": {"priority": 2}})
    gone = add(
        client, record_body("Gone", details={"genres": ["Noise"]}, copies=[copy(location_id=attic)])
    )
    assert client.delete(f"/api/v1/titles/{gone['id']}?version=1").status_code == 204
    assert offers(client) == {
        "owners": [mine],
        "location_ids": [shelf],
        "filters": {"genre": ["Dub", "Rock"], "style": ["Ska"]},
    }
    game(client, "More", expansion_of="Base", min_players=1, max_players=2)
    assert offers(client, "board_game") == {"owners": [], "location_ids": [], "filters": {}}


def test_offers_have_no_limit(client: TestClient, account: Account) -> None:
    authors = [f"Writer {number:03}" for number in range(250)]
    for start in range(0, 250, 50):
        body = record_body(f"Volume {start}", category="book", copies=[{"owner": "shared"}])
        add(client, {**body, "details": {"authors": authors[start : start + 50]}})
    assert offers(client, "book")["filters"]["author"] == authors


@pytest.mark.parametrize("path", ["titles", "offers"])
def test_no_picker_for_a_type_without_one(path: str, client: TestClient, account: Account) -> None:
    for key, code in (("magic", "no_picker"), ("nothing", "unknown_category")):
        reply = client.get(f"/api/v1/pick/{path}", params={"category": key})
        assert reply.status_code == 422
        assert reply.json()["detail"]["code"] == code


@pytest.mark.parametrize("path", ["titles", "offers"])
def test_it_needs_a_session(path: str, client: TestClient, account: Account) -> None:
    client.cookies.clear()
    assert client.get(f"/api/v1/pick/{path}?category=vinyl").status_code == 401
