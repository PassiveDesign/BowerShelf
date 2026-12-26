"""Importing a Moxfield export: invented sets and cards only."""

import csv
import json
from io import StringIO
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.api.catalogue import create_copy_of
from bowershelf.config import Settings
from bowershelf.db import Database
from tests.conftest import PASSPHRASE, Account, FakeVendors
from tests.vendor_replies import card_list, scryfall_card, two_sided_card

SCRYFALL = "api.scryfall.com"
PREVIEW = "/api/v1/imports/preview"
IMPORT = "/api/v1/imports"
COLUMNS = (
    "Count",
    "Tradelist Count",
    "Name",
    "Edition",
    "Condition",
    "Language",
    "Foil",
    "Tags",
    "Last Modified",
    "Collector Number",
    "Alter",
    "Proxy",
    "Purchase Price",
)
CARDS = [
    scryfall_card(1, collector_number="149\u2605"),
    scryfall_card(3, collector_number="7d"),
    two_sided_card(2),
    scryfall_card(4),
]


@pytest.fixture(autouse=True)
def scryfall(vendors: FakeVendors) -> None:
    def collection(request: httpx2.Request) -> httpx2.Response:
        asked = [
            (item["set"], item["collector_number"])
            for item in json.loads(request.content)["identifiers"]
        ]
        have = [card for card in CARDS if (card["set"], card["collector_number"]) in asked]
        return httpx2.Response(200, json=card_list(*reversed(have), not_found=[]))

    vendors.register("POST", SCRYFALL, "/cards/collection", collection)


def line(number: str, name: str, count: int = 1, **changed: str) -> dict[str, str]:
    row = {
        "Count": str(count),
        "Tradelist Count": str(count),
        "Name": name,
        "Edition": "abc",
        "Condition": "Near Mint",
        "Language": "English",
        "Foil": "",
        "Tags": "",
        "Last Modified": "2026-01-01 10:00:00.000000",
        "Collector Number": number,
        "Alter": "False",
        "Proxy": "False",
        "Purchase Price": "1.50",
    }
    return {**row, **{key.replace("_", " "): value for key, value in changed.items()}}


STAR = line("149\u2605", "Card 1", 2)
LETTER = line("7d", "Card 3", Foil="foil")
TWO_SIDED = line("2", "Front One // Back One", Purchase_Price="")


def export(*rows: dict[str, str]) -> str:
    out = StringIO()
    writer = csv.DictWriter(out, COLUMNS, quoting=csv.QUOTE_ALL)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def asked(text: str, owner: str = "shared", **more: Any) -> dict[str, Any]:
    return {"category": "magic", "importer": "moxfield", "text": text, "owner": owner, **more}


def preview(client: TestClient, text: str, owner: str = "shared") -> dict[str, Any]:
    reply = client.post(PREVIEW, json=asked(text, owner))
    assert reply.status_code == 200, reply.text
    found: dict[str, Any] = reply.json()
    return found


def confirm(
    client: TestClient,
    text: str,
    seen: dict[str, Any],
    add: list[int] | None = None,
    change: list[int] | None = None,
    owner: str = "shared",
    **more: Any,
) -> Any:
    """By default, everything new is added, as the page ticks it."""
    body = asked(
        text,
        owner,
        digest=seen["digest"],
        add=[item["line"] for item in seen["new"]] if add is None else add,
        change=change or [],
        **more,
    )
    return client.post(IMPORT, json=body)


def bring_in(client: TestClient, text: str, owner: str = "shared") -> dict[str, Any]:
    reply = confirm(client, text, preview(client, text, owner), owner=owner)
    assert reply.status_code == 201, reply.text
    done: dict[str, Any] = reply.json()
    return done


def everything(
    settings: Settings, without: tuple[str, ...] = ()
) -> dict[str, list[tuple[Any, ...]]]:
    with Database(settings.config_dir / "bowershelf.db").read() as connection:
        tables = [
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        ]
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in tables
            if table not in without
        }


def stacks(client: TestClient) -> dict[str, list[dict[str, Any]]]:
    titles = client.get("/api/v1/titles", params={"category": "magic", "limit": 200}).json()
    return {
        title["details"]["collector_number"]: client.get(f"/api/v1/titles/{title['id']}").json()[
            "copies"
        ]
        for title in titles["items"]
    }


def files(settings: Settings) -> list[Path]:
    return [
        path
        for folder in ("photos", "covers")
        for path in (settings.config_dir / folder).rglob("*")
    ]


def test_preview_changes_nothing(client: TestClient, account: Account, settings: Settings) -> None:
    before = everything(settings, without=("lookup_cache",))
    seen = preview(client, export(STAR, LETTER, TWO_SIDED))
    assert everything(settings, without=("lookup_cache",)) == before
    assert files(settings) == []
    assert seen["counts"] == {
        "rows": 3,
        "cards": 4,
        "titles": 3,
        "new": 3,
        "same": 0,
        "changed": 0,
        "removed": 0,
        "missing": 0,
        "unmatched": 0,
    }
    assert seen["currency"] == "AUD"
    assert seen["new"][0] == {
        "line": 1,
        "name": "Card 1",
        "detail": "ABC 149\u2605 \u00b7 nonfoil \u00b7 en \u00b7 NM",
        "quantity": 2,
        "price_cents": 150,
        "have": 0,
        "similar": False,
    }
    assert seen["earlier"] == [] and seen["unmatched_csv"] == ""


def test_the_rows_become_stacks(client: TestClient, account: Account, settings: Settings) -> None:
    place = client.post("/api/v1/locations", json={"name": "Box"}).json()["id"]
    text = export(
        STAR,
        line("7d", "card 3", Foil="foil", Language="Japanese", Condition="Damaged"),
        line("2", "Back One", Alter="True", Proxy="true", Tags="trade, blue", Purchase_Price=""),
    )
    seen = preview(client, text)
    done = confirm(client, text, seen, location_id=place)
    assert done.status_code == 201, done.text
    assert (done.json()["titles_added"], done.json()["added"], done.json()["changed"]) == (3, 3, 0)
    owned = stacks(client)
    [star], [letter], [sided] = owned["149\u2605"], owned["7d"], owned["2"]
    assert (star["quantity"], star["price_cents"], star["currency"]) == (2, 150, "AUD")
    assert (star["location_id"], star["owner"]) == (place, "shared")
    assert star["details"] == {"finish": "nonfoil", "language": "en", "condition": "NM"}
    assert letter["details"] == {"finish": "foil", "language": "ja", "condition": "DMG"}
    assert sided["notes"] == "Altered. Proxy. Tags: trade, blue"
    assert (sided["price_cents"], sided["currency"]) == (None, None)
    queued = everything(settings)["cover_jobs"]
    assert len(queued) == 3
    [batch] = everything(settings)["import_batches"]
    assert batch[-4:] == (3, 3, 0, 0)


def test_the_same_file_twice_adds_nothing(
    client: TestClient, account: Account, settings: Settings
) -> None:
    text = export(STAR, LETTER, TWO_SIDED)
    first = preview(client, text)
    assert confirm(client, text, first).status_code == 201
    again = preview(client, text)
    assert (again["new"], again["changed"], again["counts"]["same"]) == ([], [], 3)
    before = everything(settings, without=("lookup_cache", "import_batches"))
    done = confirm(client, text, again)
    assert done.status_code == 201, done.text
    assert (done.json()["added"], done.json()["titles_added"]) == (0, 0)
    assert everything(settings, without=("lookup_cache", "import_batches")) == before
    repeated = confirm(client, text, first)
    assert repeated.status_code == 409
    assert repeated.json()["detail"]["code"] == "preview_changed"


def test_rows_differing_only_by_price_stay_separate(client: TestClient, account: Account) -> None:
    text = export(STAR, line("149\u2605", "Card 1", 2, Purchase_Price="3"))
    assert bring_in(client, text)["titles_added"] == 1
    assert sorted(copy["price_cents"] for copy in stacks(client)["149\u2605"]) == [150, 300]
    again = preview(client, text)
    assert (again["new"], again["counts"]["same"]) == ([], 2)
    assert confirm(client, text, again).status_code == 201
    assert len(stacks(client)["149\u2605"]) == 2


def test_odd_collector_numbers_match(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    text = export(STAR, LETTER)
    assert preview(client, text)["counts"]["unmatched"] == 0
    bring_in(client, text)
    assert sorted(stacks(client)) == ["149\u2605", "7d"]
    [call] = vendors.calls  # the second preview and the import came from the cache
    assert json.loads(call.content)["identifiers"] == [
        {"set": "abc", "collector_number": "149\u2605"},
        {"set": "abc", "collector_number": "7d"},
    ]


def test_unmatched_rows_are_reported(client: TestClient, account: Account) -> None:
    bad = [
        line("99", "Nothing"),
        line("4", "Another Card"),
        line("4", "Card 4", Foil="etched"),
        line("4", "Card 4", 0),
        line("4", "Card 4", Foil="shiny"),
        line("4", "Card 4", Condition="Crisp"),
        line("4", "Card 4", Purchase_Price="1,5"),
        line("", "Card 4"),
        line("4", ""),
        line("4", "Card 4", Edition=""),
    ]
    reasons = [
        "There is no card with that number in that set",
        "Scryfall calls that number Card 4",
        "That card does not come in etched",
        "Count is not a whole number from 1 to 1000000",
        "Foil is not empty, foil or etched",
        "Condition is not one that is known",
        "Purchase Price is not an amount such as 1.50",
        "Collector Number is empty",
        "Name is empty",
        "Edition is empty",
    ]
    text = export(STAR, *bad)
    seen = preview(client, text)
    assert [item["reason"] for item in seen["unmatched"]] == reasons
    assert [item["line"] for item in seen["unmatched"]] == list(range(2, 12))
    back = list(csv.DictReader(StringIO(seen["unmatched_csv"])))
    assert back == [{**row, "Reason": reason} for row, reason in zip(bad, reasons, strict=True)]
    done = confirm(client, text, seen)
    assert done.status_code == 201 and done.json()["added"] == 1
    assert list(stacks(client)) == ["149\u2605"]
    refused = confirm(client, text, preview(client, text), add=[2])
    assert refused.json()["detail"]["code"] == "bad_selection"


def test_a_newer_export(client: TestClient, account: Account) -> None:
    bring_in(client, export(STAR, LETTER, TWO_SIDED))
    newer = export(
        line("149\u2605", "Card 1", 5),
        line("2", "Front One // Back One", Purchase_Price="9.00"),
        line("4", "Card 4"),
    )
    seen = preview(client, newer)
    assert seen["changed"] == [
        {
            "line": 1,
            "name": "Card 1",
            "detail": "ABC 149\u2605 \u00b7 nonfoil \u00b7 en \u00b7 NM",
            "from": 2,
            "to": 5,
        }
    ]
    assert [(item["line"], item["similar"], item["have"]) for item in seen["new"]] == [
        (2, True, 1),
        (3, False, 0),
    ]
    assert sorted(item["name"] for item in seen["missing"]) == [
        "Card 3",
        "Front One // Back One",
    ]
    # Nothing is changed that was not approved.
    assert confirm(client, newer, seen, add=[3]).status_code == 201
    assert stacks(client)["149\u2605"][0]["quantity"] == 2
    later = preview(client, newer)
    assert confirm(client, newer, later, add=[], change=[1]).status_code == 201
    owned = stacks(client)
    assert owned["149\u2605"][0]["quantity"] == 5
    assert len(owned["7d"]) == 1 and len(owned["2"]) == 1  # missing rows are left alone
    assert preview(client, newer)["changed"] == []


def test_a_deleted_copy_is_not_added_again_by_itself(client: TestClient, account: Account) -> None:
    text = export(STAR, LETTER)
    bring_in(client, text)
    title = client.get("/api/v1/titles", params={"q": "Card 1"}).json()["items"][0]
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    seen = preview(client, text)
    assert (seen["new"], [item["line"] for item in seen["removed"]]) == ([], [1])
    assert confirm(client, text, seen).json()["added"] == 0
    seen = preview(client, text)
    done = confirm(client, text, seen, add=[1])
    assert done.status_code == 201 and done.json()["titles_added"] == 1
    assert preview(client, text)["counts"]["same"] == 2


def test_an_edit_here_makes_an_old_preview_stale(client: TestClient, account: Account) -> None:
    bring_in(client, export(STAR))
    newer = export(line("149\u2605", "Card 1", 3))
    seen = preview(client, newer)
    [copy] = stacks(client)["149\u2605"]
    edit = {"version": copy["version"], "changes": {"quantity": 7}}
    assert client.patch(f"/api/v1/copies/{copy['id']}", json=edit).status_code == 200
    assert confirm(client, newer, seen, change=[1]).status_code == 409
    again = preview(client, newer)
    assert (again["changed"][0]["from"], again["changed"][0]["to"]) == (7, 3)


def test_the_other_owner(client: TestClient, account: Account, settings: Settings) -> None:
    body = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    other = client.post("/api/v1/users", json=body).json()["id"]
    text = export(STAR)
    bring_in(client, text)
    seen = preview(client, text, other)
    assert [item["have"] for item in seen["new"]] == [2]
    assert [item["owner"] for item in seen["earlier"]] == ["shared"]
    assert bring_in(client, text, other)["titles_added"] == 0
    assert sorted(copy["owner"] for copy in stacks(client)["149\u2605"]) == sorted(
        ["shared", other]
    )


def test_identical_rows_in_another_order(client: TestClient, account: Account) -> None:
    first, second = line("7d", "Card 3", 1), line("7d", "Card 3", 4)
    bring_in(client, export(first, second))
    again = preview(client, export(second, first))
    assert (again["new"], again["changed"], again["counts"]["same"]) == ([], [], 2)


def test_a_title_typed_by_hand_is_used(client: TestClient, account: Account) -> None:
    body = {
        "category": "magic",
        "name": "Typed",
        "details": {"set_code": "ABC", "collector_number": "7D"},
        "copies": [{"owner": "shared", "details": {"finish": "nonfoil"}}],
    }
    assert client.post("/api/v1/titles", json=body).status_code == 201
    text = export(LETTER)
    assert preview(client, text)["new"][0]["have"] == 1
    assert bring_in(client, text)["titles_added"] == 0


def test_a_busy_vendor_during_the_preview(
    client: TestClient, account: Account, settings: Settings, vendors: FakeVendors
) -> None:
    vendors.register("POST", SCRYFALL, "/cards/collection", httpx2.Response(429))
    before = everything(settings)
    reply = client.post(PREVIEW, json=asked(export(STAR)))
    assert reply.status_code == 503 and reply.headers["retry-after"] == "30"
    assert reply.json()["detail"]["code"] == "lookup_busy"
    assert everything(settings) == before


def test_a_failure_in_the_middle_writes_nothing(
    client: TestClient,
    account: Account,
    settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from bowershelf.api import imports as routes

    text = export(STAR, LETTER)
    seen = preview(client, text)
    real = create_copy_of
    made: list[object] = []

    def fail_on_the_second(*args: Any) -> Any:
        if made:
            raise RuntimeError("stop")
        made.append(real(*args))
        return made[0]

    monkeypatch.setattr(routes, "create_copy_of", fail_on_the_second)
    before = everything(settings)
    with pytest.raises(RuntimeError):
        confirm(client, text, seen)
    assert everything(settings) == before


def test_a_byte_order_mark_is_dropped(client: TestClient, account: Account) -> None:
    assert preview(client, "\ufeff" + export(STAR))["counts"]["new"] == 1


@pytest.mark.parametrize(
    ("text", "words"),
    [
        ("", "no Count"),
        ('"Count","Name"\r\n', "Edition, Condition, Language, Foil, Collector Number"),
        (",".join(COLUMNS) + "\r\n" + "x" * 200_000, "cannot be read"),
        (",".join(COLUMNS) + "\r\n" + "1\r\n" * 10_001, "10000 rows at most"),
    ],
)
def test_a_file_that_is_not_an_export(
    client: TestClient, account: Account, text: str, words: str, vendors: FakeVendors
) -> None:
    reply = client.post(PREVIEW, json=asked(text))
    assert reply.status_code == 422, reply.text
    assert words in reply.json()["detail"]["message"]
    assert vendors.calls == []


@pytest.mark.parametrize(
    ("changed", "code"),
    [
        ({"category": "vinyl"}, "unknown_import"),
        ({"importer": "other"}, "unknown_import"),
        ({"owner": "00000000-0000-4000-8000-000000000000"}, "unknown_owner"),
    ],
)
def test_bad_choices(
    client: TestClient, account: Account, changed: dict[str, str], code: str
) -> None:
    reply = client.post(PREVIEW, json={**asked(export(STAR)), **changed})
    assert reply.status_code == 422 and reply.json()["detail"]["code"] == code


def test_an_unknown_location_writes_nothing(
    client: TestClient, account: Account, settings: Settings, app: FastAPI
) -> None:
    text = export(STAR)
    seen = preview(client, text)
    before = everything(settings)
    reply = confirm(client, text, seen, location_id="00000000-0000-4000-8000-000000000000")
    assert reply.json()["detail"]["code"] == "unknown_location"
    assert everything(settings) == before
