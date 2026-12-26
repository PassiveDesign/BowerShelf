"""What counts as the same thing (hard problem 4: keep both, and flag)."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import duplicates, store
from tests.conftest import Account
from tests.records import EAN13, add, card_body, record_body
from tests.test_bin import delete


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
