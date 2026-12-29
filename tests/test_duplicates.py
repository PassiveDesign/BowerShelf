"""What counts as the same thing (hard problem 4: keep both, and flag)."""

import random
import sqlite3
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import bin as deleted_things
from bowershelf import duplicates, store
from bowershelf.categories.contract import Category
from bowershelf.store import Record
from bowershelf.writer import fresh
from tests.conftest import Account, FakeClock
from tests.records import EAN13, add, card_body, copy, record_body
from tests.test_bin import delete, restore


def same(client: TestClient, app: FastAPI, title: dict[str, Any]) -> list[str]:
    category = app.state.registry.get(title["category"])
    with app.state.database.read() as connection:
        found = store.get(connection, "title", title["id"])
        assert found is not None
        return duplicates.same_titles(connection, category, found)


def pressing(client: TestClient, number: int | None, **fields: Any) -> dict[str, Any]:
    details: dict[str, Any] = {"artists": ["Artist One"]}
    if number is not None:
        details["discogs_id"] = number
    return add(client, record_body(details=details, **fields))


def test_two_editions_with_their_own_ids_are_never_the_same(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    first = pressing(client, 1, barcodes=[EAN13])
    second = pressing(client, 2, barcodes=[EAN13])
    assert same(client, app, first) == []
    assert same(client, app, second) == []
    third = pressing(client, 2)
    assert same(client, app, third) == [second["id"]]
    # Without an id the barcode and the name decide, whatever the other one has.
    plain = pressing(client, None, barcodes=[EAN13])
    assert set(same(client, app, plain)) == {first["id"], second["id"], third["id"]}


def test_a_barcode_or_a_name_with_its_creators(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    first = add(client, record_body("Caf\u00e9 Songs", barcodes=[EAN13]))
    by_name = add(client, record_body("CAFE SONGS"))
    by_code = add(client, record_body("Other Words", barcodes=[EAN13]))
    add(client, record_body("Cafe Songs", details={"artists": ["Artist Two"]}))
    assert set(same(client, app, first)) == {by_name["id"], by_code["id"]}
    assert same(client, app, by_code) == [first["id"]]


def test_a_card_is_one_printing(client: TestClient, app: FastAPI, account: Account) -> None:
    first = add(client, card_body("Card One"))
    again = add(client, card_body("Another spelling"))
    other = {"set_code": "abc", "collector_number": "7d"}
    add(client, card_body("Card One", details=other))
    assert same(client, app, first) == [again["id"]]


def test_other_categories_and_deleted_titles_do_not_count(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    first = add(client, record_body("Card One", details={}))
    add(client, card_body("Card One"))
    gone = add(client, record_body("Card One", details={}))
    assert same(client, app, first) == [gone["id"]]
    delete(client, f"titles/{gone['id']}")
    assert same(client, app, first) == []


def every_title(connection: sqlite3.Connection, category: Category, title: Record) -> list[str]:
    """The rules applied to every live title of the category, as before the index."""
    rows = connection.execute(
        "SELECT id FROM titles WHERE category = ? AND deleted_at IS NULL AND id <> ?"
        " ORDER BY created_at, id",
        (category.key, title["id"]),
    ).fetchall()
    ids = duplicates._identities(category, title)
    codes, named = set(title["barcodes"]), duplicates._named(category, title)
    found = []
    for row in rows:
        other = store.get(connection, "title", row[0])
        assert other is not None
        theirs = duplicates._identities(category, other)
        if ids and theirs:
            same = bool(ids & theirs)
        else:
            same = bool(codes & set(other["barcodes"])) or (
                duplicates._named(category, other) == named
            )
        if same:
            found.append(other["id"])
    return found


def invented(key: str, dice: random.Random) -> dict[str, Any]:
    """Details with or without what the category knows a title by. Few values, to collide."""
    people = dice.sample(["Ann", "ANN", "Bj\u00f6rn", "Bjorn", "Cy"], dice.randint(0, 2))
    number = dice.choice([None, None, 1, 2, 3])
    if key in ("vinyl", "cd"):
        return {"artists": people, **({"discogs_id": number} if number else {})}
    if key == "book":
        return {"authors": people, **({"isbn": f"isbn-{number}"} if number else {})}
    if key == "video_game":
        extra = {"igdb_id": number, "platform": dice.choice(["One", "Two", ""])}
        return {"developer": dice.choice(["Ann", "ann", ""]), **(extra if number else {})}
    if key == "board_game":
        return {"designers": people, **({"bgg_id": number} if number else {})}
    printing = {"set_code": "ABC", "collector_number": str(number)} if number else {}
    card = {"scryfall_id": f"card-{dice.randint(1, 3)}"} if dice.random() < 0.3 else {}
    return {**printing, **card}


def agreed(app: FastAPI) -> int:
    """Every live title gets the same list, in the same order, both ways. How many matched."""
    matched = 0
    with app.state.database.read() as connection:
        rows = connection.execute("SELECT id FROM titles WHERE deleted_at IS NULL").fetchall()
        for row in rows:
            title = store.get(connection, "title", row[0])
            assert title is not None
            category = app.state.registry.get(title["category"])
            expected = every_title(connection, category, title)
            assert duplicates.same_titles(connection, category, title) == expected
            matched += bool(expected)
    return matched


def test_the_index_finds_what_reading_every_title_found(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    dice = random.Random(6)  # noqa: S311 - the same titles every run
    keys = ["vinyl", "cd", "book", "video_game", "board_game", "magic"]
    made: list[str] = []
    with app.state.database.write() as connection:
        for _ in range(600):
            key = dice.choice(keys)
            clock.advance(seconds=dice.choice([0, 1]))
            title_id = str(uuid4())
            title = {
                **fresh(title_id, clock.now()),
                "category": key,
                "name": dice.choice(["Caf\u00e9", "CAFE", "Blue", "Red", "Green", "Gold"]),
                "year": None,
                "cover_photo_id": None,
                "details": invented(key, dice),
                "details_version": 1,
                "barcodes": dice.sample(["1", "2", "3"], dice.choice([0, 0, 0, 1, 2])),
            }
            store.insert(connection, "title", title)
            duplicates.reindex(connection, app.state.registry, title_id)
            made.append(title_id)
    assert agreed(app) > 100

    def current(title_id: str) -> Record:
        found: Record = client.get(f"/api/v1/titles/{title_id}").json()
        return found

    # After an edit, a deletion, a restore and a purge.
    edited, gone, back = made[0], made[1], made[2]
    changed = client.patch(
        f"/api/v1/titles/{edited}",
        json={"version": current(edited)["version"], "changes": {"name": "Blue"}},
    )
    assert changed.status_code == 200, changed.text
    delete(client, f"titles/{gone}")
    restore(client, delete(client, f"titles/{back}"))
    agreed(app)
    clock.advance(days=31)
    deleted_things.purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    agreed(app)
    with app.state.database.read() as connection:
        left = connection.execute("SELECT COUNT(*) FROM title_keys WHERE title_id = ?", (gone,))
        assert left.fetchone()[0] == 0


def test_both_sides_say_their_category(client: TestClient, app: FastAPI, account: Account) -> None:
    first = add(client, record_body("Twice"))
    entry = {
        "type": "title",
        "id": str(uuid4()),
        "data": record_body("Twice", copies=[copy(id=str(uuid4()))]),
    }
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    )
    assert reply.json()["results"][0]["possible_duplicates"] == [first["id"]]
    (flag,) = client.get("/api/v1/duplicates").json()["items"]
    assert flag["first"]["category"] == flag["second"]["category"] == "vinyl"
