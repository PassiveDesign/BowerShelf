from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.conftest import Account, FakeClock
from tests.records import EAN8, EAN13, UPCA, add, card_body, copy, record_body


def code(response: Any, status: int) -> str:
    assert response.status_code == status, response.text
    detail = response.json()["detail"]
    assert isinstance(detail, dict), detail
    return str(detail["code"])


def names(client: TestClient, query: str = "") -> list[str]:
    response = client.get(f"/api/v1/titles?{query}")
    assert response.status_code == 200, response.text
    return [item["name"] for item in response.json()["items"]]


def change(client: TestClient, path: str, version: int, **changes: Any) -> Any:
    return client.patch(f"/api/v1/{path}", json={"version": version, "changes": changes})


def test_hand_entry_of_a_record(client: TestClient, account: Account) -> None:
    title_id = str(uuid4())
    body = record_body(
        id=title_id.upper(),
        year=1973,
        barcodes=[UPCA],
        copies=[
            copy(
                account.user_id,
                price_cents=2500,
                purchase_date="2026-01-02",
                bought_from="Shop One",
                notes="Invented",
                details={"media_condition": "VG+", "sleeve_condition": "generic"},
            )
        ],
    )
    created = add(client, body)
    assert created["id"] == title_id
    assert created["barcodes"] == ["0" + UPCA]
    assert created["version"] == 1
    [first] = created["copies"]
    assert first["owner"] == account.user_id
    assert (first["currency"], first["quantity"]) == ("AUD", 1)
    assert client.get(f"/api/v1/titles/{title_id}").json() == created
    assert code(client.post("/api/v1/titles", json=body), 409) == "id_exists"


def test_hand_entry_of_a_card_stack(client: TestClient, account: Account) -> None:
    created = add(client, card_body())
    assert created["details"] == {"set_code": "abc", "collector_number": "149\u2605"}
    assert created["copies"][0]["quantity"] == 4
    assert created["copies"][0]["details"] == {"finish": "foil", "language": "en"}
    second = client.post(
        "/api/v1/copies",
        json={"title_id": created["id"], **copy(details={"finish": "nonfoil"})},
    )
    assert second.status_code == 201
    assert len(client.get(f"/api/v1/titles/{created['id']}").json()["copies"]) == 2


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (record_body(copies=[copy(quantity=2)]), "stacks_not_allowed"),
        (card_body(barcodes=[EAN13]), "barcodes_not_used"),
        (record_body(barcodes=["123"]), "bad_barcode"),
        (record_body(category="stamps"), "unknown_category"),
        (record_body(copies=[copy(str(uuid4()))]), "unknown_owner"),
        (record_body(copies=[copy(location_id=str(uuid4()))]), "unknown_location"),
        (record_body(copies=[copy(currency="AUD")]), "currency_without_price"),
        (record_body(details={"mood": "calm"}), "invalid_details"),
        (record_body(details={"release_date": "1973-02-30"}), "invalid_details"),
        (record_body(copies=[copy(details={"media_condition": "LP"})]), "invalid_details"),
        (card_body(copies=[copy()]), "invalid_details"),
    ],
)
def test_refused_entries_write_nothing(
    client: TestClient, app: FastAPI, account: Account, body: dict[str, Any], expected: str
) -> None:
    assert code(client.post("/api/v1/titles", json=body), 422) == expected
    with app.state.database.read() as connection:
        assert connection.execute("SELECT COUNT(*) FROM titles").fetchone()[0] == 0
        assert connection.execute("SELECT COUNT(*) FROM changes").fetchone()[0] == 1


def test_owner_and_a_copy_are_required(client: TestClient, account: Account) -> None:
    for body in (record_body(copies=[]), record_body(copies=[{}])):
        assert client.post("/api/v1/titles", json=body).status_code == 422


def test_save_rules(client: TestClient, account: Account) -> None:
    created = add(client, record_body(copies=[copy(price_cents=100, currency="NZD")]))
    title, first = f"titles/{created['id']}", f"copies/{created['copies'][0]['id']}"
    assert code(change(client, title, 1, category="magic"), 422) == "invalid_changes"
    assert code(change(client, first, 1, title_id=str(uuid4())), 422) == "invalid_changes"
    assert code(change(client, first, 1, owner=None), 422) == "invalid_changes"
    assert code(change(client, first, 1, quantity=2), 422) == "stacks_not_allowed"
    for value in ("x", None):
        refused = change(client, title, 1, details={"mood": value})
        assert code(refused, 422) == "invalid_details"
    priced = change(client, first, 1, price_cents=200).json()
    assert (priced["price_cents"], priced["currency"], priced["version"]) == (200, "NZD", 2)
    cleared = change(client, first, 2, price_cents=None).json()
    assert (cleared["price_cents"], cleared["currency"]) == (None, None)
    assert code(change(client, first, 3, currency="AUD"), 422) == "currency_without_price"
    again = change(client, first, 3, price_cents=5).json()
    assert again["currency"] == "AUD"


def test_card_takes_no_barcodes_when_saved(client: TestClient, account: Account) -> None:
    created = add(client, card_body())
    refused = change(client, f"titles/{created['id']}", 1, barcodes=[EAN13])
    assert code(refused, 422) == "barcodes_not_used"


def test_a_save_that_changes_nothing_writes_nothing(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    created = add(client, record_body(barcodes=[UPCA]))

    def written() -> list[int]:
        with app.state.database.read() as connection:
            return [
                connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
                for table in ("changes", "history")
            ]

    before = written()
    same = change(
        client,
        f"titles/{created['id']}",
        1,
        name=" Album One ",
        barcodes=["0" + UPCA],
        details={"label": "Label One", "country": None},
    )
    assert (same.status_code, same.json()["version"]) == (200, 1)
    assert written() == before


def test_delete_rules(client: TestClient, app: FastAPI, account: Account) -> None:
    location = client.post("/api/v1/locations", json={"name": "Shelf"}).json()
    taken = client.post("/api/v1/locations", json={"name": "SHELF"})
    assert code(taken, 409) == "name_taken"
    created = add(client, record_body(copies=[copy(location_id=location["id"]), copy()]))
    first, second = created["copies"]
    held = next(c for c in created["copies"] if c["location_id"])
    other = first if held is second else second
    busy = client.delete(f"/api/v1/locations/{location['id']}?version=1")
    assert code(busy, 409) == "location_in_use"
    assert client.delete(f"/api/v1/copies/{other['id']}?version=1").status_code == 204
    last = client.delete(f"/api/v1/copies/{held['id']}?version=1")
    assert code(last, 409) == "last_copy"

    assert client.delete(f"/api/v1/titles/{created['id']}?version=1").status_code == 204
    assert client.get(f"/api/v1/titles/{created['id']}").status_code == 404
    assert names(client) == []
    assert client.delete(f"/api/v1/locations/{location['id']}?version=1").status_code == 204
    assert client.get("/api/v1/locations").json() == []
    assert client.post("/api/v1/locations", json={"name": "Shelf"}).status_code == 201
    with app.state.database.read() as connection:
        deletes = [
            row["entity_type"]
            for row in connection.execute(
                "SELECT entity_type FROM changes WHERE op = 'delete' ORDER BY seq"
            )
        ]
        kept = connection.execute(
            "SELECT COUNT(*) FROM copies WHERE deleted_at IS NOT NULL"
        ).fetchone()[0]
    assert deletes == ["copy", "copy", "title", "location"]
    assert kept == 2


def test_missing_records(client: TestClient, account: Account) -> None:
    missing = uuid4()
    for path in ("titles", "copies", "locations"):
        assert change(client, f"{path}/{missing}", 1).status_code == 404
        assert client.delete(f"/api/v1/{path}/{missing}?version=1").status_code == 404
    refused = client.post("/api/v1/copies", json={"title_id": str(missing), **copy()})
    assert refused.status_code == 404
    assert client.get(f"/api/v1/history/title/{missing}").status_code == 404


@pytest.mark.parametrize(
    "path",
    ["titles", "locations", f"titles/{uuid4()}", f"history/title/{uuid4()}"],
)
def test_sign_in_is_required(client: TestClient, path: str) -> None:
    assert client.get(f"/api/v1/{path}").status_code == 401


def test_barcodes_are_shared_and_found_in_either_form(client: TestClient, account: Account) -> None:
    add(client, record_body("Two codes", barcodes=[UPCA, EAN8]))
    add(client, record_body("Same code", barcodes=["0" + UPCA]))
    add(client, record_body("Other", barcodes=[EAN13]))
    assert names(client, f"barcode={UPCA}") == ["Same code", "Two codes"]
    assert names(client, f"barcode=0{UPCA}") == ["Same code", "Two codes"]
    assert names(client, f"barcode={EAN8}") == ["Two codes"]
    assert code(client.get("/api/v1/titles?barcode=12"), 422) == "bad_barcode"


def test_filters(client: TestClient, account: Account) -> None:
    shelf = client.post("/api/v1/locations", json={"name": "Shelf"}).json()["id"]
    add(
        client,
        record_body(
            "A",
            details={"genres": ["Jazz", "Funk"], "styles": ["Modal"], "label": "North"},
            copies=[
                copy(
                    account.user_id,
                    location_id=shelf,
                    details={"media_condition": "NM", "sleeve_condition": "VG"},
                )
            ],
        ),
    )
    add(client, record_body("B", details={"genres": ["Rock"], "label": "South"}))
    add(
        client,
        card_body(
            "C",
            details={
                "set_code": "XYZ",
                "collector_number": "7d",
                "rarity": "rare",
                "colours": ["U", "R"],
            },
            copies=[copy(details={"finish": "etched", "language": "ja", "condition": "LP"})],
        ),
    )
    assert names(client) == ["A", "B", "C"]
    assert names(client, "category=vinyl") == ["A", "B"]
    assert names(client, f"owner={account.user_id}") == ["A"]
    assert names(client, "owner=shared") == ["B", "C"]
    assert names(client, f"location_id={shelf}") == ["A"]
    for chosen, expected in (
        ("genre:Funk", "A"),
        ("style:Modal", "A"),
        ("label:South", "B"),
        ("media_condition:NM", "A"),
        ("sleeve_condition:VG", "A"),
    ):
        assert names(client, f"category=vinyl&filter={chosen}") == [expected], chosen
    for chosen in (
        "set:xyz",
        "rarity:rare",
        "colour:R",
        "finish:etched",
        "language:ja",
        "condition:LP",
    ):
        assert names(client, f"category=magic&filter={chosen}") == ["C"], chosen
    assert names(client, "category=vinyl&filter=genre:Jazz&filter=label:South") == []
    assert names(client, "category=vinyl&filter=genre:Jazz&filter=genre:Funk") == ["A"]
    page = client.get("/api/v1/titles?limit=1&offset=1").json()
    assert ([item["name"] for item in page["items"]], page["total"]) == (["B"], 3)


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("filter=genre:Jazz", "category_required"),
        ("category=vinyl&filter=finish:foil", "unknown_filter"),
        ("category=vinyl&filter=genre", "bad_filter"),
        ("sort=artist", "unknown_sort"),
        ("category=magic&sort=artist", "unknown_sort"),
        ("category=stamps", "unknown_category"),
    ],
)
def test_refused_queries(client: TestClient, account: Account, query: str, expected: str) -> None:
    assert code(client.get(f"/api/v1/titles?{query}"), 422) == expected


def test_sorts(client: TestClient, account: Account, clock: FakeClock) -> None:
    for name, year, artist, label in (
        ("bravo", 1990, "Zed", "alpha label"),
        ("Alpha", None, "amy", "Gamma"),
        ("charlie", 1970, "Bob", "beta"),
    ):
        details = {"artists": [artist], "label": label}
        add(client, record_body(name, year=year, details=details))
        clock.advance(seconds=1)
    assert names(client) == ["Alpha", "bravo", "charlie"]
    assert names(client, "order=desc") == ["charlie", "bravo", "Alpha"]
    assert names(client, "sort=created_at") == ["bravo", "Alpha", "charlie"]
    assert names(client, "sort=year") == ["charlie", "bravo", "Alpha"]
    assert names(client, "sort=year&order=desc") == ["bravo", "charlie", "Alpha"]
    assert names(client, "category=vinyl&sort=artist") == ["Alpha", "charlie", "bravo"]
    assert names(client, "category=vinyl&sort=label") == ["bravo", "charlie", "Alpha"]


def test_card_sorts(client: TestClient, account: Account) -> None:
    for name, set_code, number in (("one", "bbb", "2"), ("two", "aaa", "3"), ("three", "ccc", "1")):
        add(client, card_body(name, details={"set_code": set_code, "collector_number": number}))
    assert names(client, "category=magic&sort=set") == ["two", "one", "three"]
    assert names(client, "category=magic&sort=collector_number") == ["three", "one", "two"]


def test_price_sort(client: TestClient, account: Account) -> None:
    def priced(name: str, number: int, *prices: int | None) -> dict[str, Any]:
        copies = [copy(price_cents=price) if price is not None else copy() for price in prices]
        return add(
            client, record_body(name, id=f"00000000-0000-4000-8000-{number:012}", copies=copies)
        )

    priced("several", 1, 900, 300, None)
    dropped = priced("cheapest deleted", 2, 100, 800)
    priced("unpriced", 3, None)
    priced("tie first", 4, 500)
    priced("tie second", 5, 500)
    priced("unpriced later", 6, None)
    cheapest = next(c for c in dropped["copies"] if c["price_cents"] == 100)
    assert client.delete(f"/api/v1/copies/{cheapest['id']}?version=1").status_code == 204

    assert names(client, "sort=price") == [
        "several",
        "tie first",
        "tie second",
        "cheapest deleted",
        "unpriced",
        "unpriced later",
    ]
    assert names(client, "sort=price&order=desc") == [
        "cheapest deleted",
        "tie first",
        "tie second",
        "several",
        "unpriced",
        "unpriced later",
    ]
    # Filters on copies do not change which price is used.
    assert names(client, "sort=price&owner=shared") == names(client, "sort=price")


LONG = "x" * 501


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (record_body(category="x" * 65), None),
        (record_body(barcodes=["1" * 65]), None),
        (record_body(copies=[copy(bought_from=LONG)]), None),
        (record_body(copies=[copy(notes="x" * 10_001)]), None),
        (record_body(details={"label": LONG}), "invalid_details"),
        (record_body(details={"artists": [LONG]}), "invalid_details"),
        (record_body(details={"genres": ["x"] * 101}), "invalid_details"),
        (record_body(details={"track_list": [{}] * 501}), "invalid_details"),
        (card_body(details={"set_code": LONG, "collector_number": "1"}), "invalid_details"),
        (card_body(details={"set_code": "a", "collector_number": LONG}), "invalid_details"),
        (
            card_body(details={"set_code": "a", "collector_number": "1", "faces": [{}] * 11}),
            "invalid_details",
        ),
    ],
)
def test_over_long_values_are_refused(
    client: TestClient, account: Account, body: dict[str, Any], expected: str | None
) -> None:
    response = client.post("/api/v1/titles", json=body)
    assert response.status_code == 422, response.text
    if expected:
        assert code(response, 422) == expected
    assert names(client) == []


def test_over_long_changes_and_filters_are_refused(client: TestClient, account: Account) -> None:
    created = add(client, record_body())
    title = f"titles/{created['id']}"
    item = f"copies/{created['copies'][0]['id']}"
    for path, changes in (
        (title, {"barcodes": ["1" * 65]}),
        (item, {"bought_from": LONG}),
        (item, {"notes": "x" * 10_001}),
    ):
        assert code(change(client, path, 1, **changes), 422) == "invalid_changes"
    assert change(client, item, 1, notes="x" * 10_000).status_code == 200
    for params in (
        {"category": "vinyl", "filter": ["genre:a"] * 21},
        {"category": "vinyl", "filter": "genre:" + "x" * 600},
    ):
        assert client.get("/api/v1/titles", params=params).status_code == 422
    assert client.get(
        "/api/v1/titles", params={"category": "vinyl", "filter": ["genre:a"] * 20}
    ).is_success


def test_a_record_longer_than_a_limit_is_still_read(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    created = add(client, record_body())
    with app.state.database.write() as connection:
        connection.execute(
            "UPDATE titles SET details = json_set(details, '$.label', ?)", ("x" * 2000,)
        )
        connection.execute("UPDATE copies SET notes = ?", ("x" * 20_000,))
    stored = client.get(f"/api/v1/titles/{created['id']}").json()
    assert len(stored["details"]["label"]) == 2000
    assert len(stored["copies"][0]["notes"]) == 20_000


def test_spaces_are_still_trimmed_from_details(client: TestClient, account: Account) -> None:
    created = add(client, record_body(details={"label": "  Label One  "}))
    assert created["details"] == {"label": "Label One"}


def test_every_delete_names_its_group(client: TestClient, app: FastAPI, account: Account) -> None:
    created = add(client, record_body(copies=[copy(), copy()]))
    first, second = created["copies"]
    one = client.delete(f"/api/v1/copies/{first['id']}?version=1")
    both = client.delete(f"/api/v1/titles/{created['id']}?version=1")
    assert one.status_code == both.status_code == 204
    alone = one.headers["X-BowerShelf-Deletion-Id"]
    together = both.headers["X-BowerShelf-Deletion-Id"]
    assert alone != together
    with app.state.database.read() as connection:
        groups = dict(connection.execute("SELECT id, deletion_id FROM copies").fetchall())
        title = connection.execute("SELECT deletion_id FROM titles").fetchone()[0]
    assert groups == {first["id"]: alone, second["id"]: together}
    assert title == together


def listed(client: TestClient, query: str = "") -> dict[str, Any]:
    response = client.get(f"/api/v1/titles?{query}")
    assert response.status_code == 200, response.text
    return {item["name"]: item["summary"] for item in response.json()["items"]}


def place(client: TestClient, name: str) -> str:
    return str(client.post("/api/v1/locations", json={"name": name}).json()["id"])


def want(app: FastAPI, title_id: str, user_id: str) -> None:
    with app.state.database.write() as connection:
        connection.execute(
            "INSERT INTO wishlist_entries (id, title_id, user_id, created_at, updated_at)"
            " VALUES (?, ?, ?, 'now', 'now')",
            (str(uuid4()), title_id, user_id),
        )


def test_a_list_row_sums_up_its_copies(client: TestClient, app: FastAPI, account: Account) -> None:
    shelf = place(client, "Shelf")
    stack = copy(quantity=3, details={"finish": "foil"}, price_cents=500, currency="NZD")
    other = copy(account.user_id, location_id=shelf, details={"finish": "nonfoil"}, price_cents=900)
    created = add(client, card_body(copies=[stack, other]))
    want(app, created["id"], account.user_id)
    summary = listed(client)["Card One"]
    summary["owners"].sort(key=lambda owner: owner != "shared")  # same-second copies
    assert summary == {
        "copies": 2,
        "quantity": 4,
        "owners": ["shared", account.user_id],
        "location_ids": [shelf],
        "lowest_price": {"cents": 500, "currency": "NZD"},
        "wanted_by": [account.user_id],
        "cover": None,
        "last_played": None,
        "ratings": [],
        "statuses": [],
    }


def test_one_copy_must_meet_every_copy_filter(client: TestClient, account: Account) -> None:
    shelf = place(client, "Shelf")
    mine = copy(account.user_id, details={"finish": "nonfoil"})
    shared = copy(location_id=shelf, details={"finish": "foil"})
    add(client, card_body(copies=[mine, shared]))
    me = f"owner={account.user_id}"
    assert list(listed(client, me)) == ["Card One"]
    assert list(listed(client, f"location_id={shelf}")) == ["Card One"]
    assert listed(client, f"{me}&location_id={shelf}") == {}
    assert listed(client, f"category=magic&filter=finish:foil&{me}") == {}
    assert list(listed(client, f"category=magic&filter=finish:nonfoil&{me}")) == ["Card One"]
    assert list(listed(client, "category=magic&filter=finish:foil&owner=shared")) == ["Card One"]


def test_owned_and_wanted(client: TestClient, app: FastAPI, account: Account) -> None:
    add(client, record_body("Owned"))
    wanted = add(client, record_body("Wanted"))
    want(app, wanted["id"], account.user_id)
    with app.state.database.write() as connection:
        connection.execute("DELETE FROM copies WHERE title_id = ?", (wanted["id"],))
    assert list(listed(client, "owned=true")) == ["Owned"]
    assert list(listed(client, "owned=false")) == ["Wanted"]
    assert list(listed(client, "wishlist=any")) == ["Wanted"]
    assert list(listed(client, f"wishlist={account.user_id}")) == ["Wanted"]
    assert listed(client, f"wishlist={uuid4()}") == {}
    assert len(listed(client)) == 2


def test_filter_values(client: TestClient, account: Account) -> None:
    add(client, record_body("A", details={"genres": ["Jazz", "Rock"]}))
    gone = add(client, record_body("B", details={"genres": ["Folk"]}))
    add(client, record_body("C", details={"genres": ["Rock"]}, copies=[copy(), copy()]))
    client.delete(f"/api/v1/titles/{gone['id']}?version=1")
    assert client.get("/api/v1/categories/vinyl/values/genre").json() == [
        {"value": "Rock", "count": 2},
        {"value": "Jazz", "count": 1},
    ]
    assert client.get("/api/v1/categories/vinyl/values/media_condition").json() == []
    assert client.get("/api/v1/categories/vinyl/values/nothing").status_code == 404
    assert client.get("/api/v1/categories/nothing/values/genre").status_code == 404


def test_home_and_settings(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    created = [add(client, record_body(f"Album {number}")) for number in range(9)]
    clock.advance(minutes=1)
    client.post("/api/v1/copies", json={"title_id": created[0]["id"], **copy()})
    stack = add(client, card_body())
    with app.state.database.write() as connection:
        connection.execute("UPDATE titles SET category = 'zz' WHERE id = ?", (stack["id"],))
    want(app, created[1]["id"], account.user_id)
    home = client.get("/api/v1/home").json()
    names = [item["name"] for item in home["recent"]]
    assert len(names) == 8 and names[:2] == ["Card One", "Album 0"]
    assert home["recent"][1]["summary"]["copies"] == 2
    assert home["counts"] == [
        {"category": "vinyl", "titles": 9, "quantity": 10},
        {"category": "zz", "titles": 1, "quantity": 4},
    ]
    assert home["wanted"] == 1
    settings = client.get("/api/v1/settings").json()
    assert settings["currency"] == "AUD"
    assert settings["photo_max_bytes"] == 25 * 1024 * 1024


def test_recent_is_one_category_by_newest_copy(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    wish = add(client, record_body("Got Later", copies=[], wishlist={"priority": 2}))
    clock.advance(minutes=1)
    for number in range(9):
        add(client, record_body(f"Album {number}"))
    clock.advance(minutes=1)
    add(client, card_body())
    clock.advance(minutes=1)
    client.post("/api/v1/copies", json={"title_id": wish["id"], **copy()})
    reply = client.get("/api/v1/recent?category=vinyl")
    assert reply.status_code == 200, reply.text
    names = [item["name"] for item in reply.json()["items"]]
    assert len(names) == 8 and names[0] == "Got Later" and "Card One" not in names
    assert reply.json()["items"][0]["summary"]["copies"] == 1
    assert client.get("/api/v1/recent?category=nothing").json() == {"items": []}
    assert client.get("/api/v1/recent").status_code == 422


def test_a_category_the_server_no_longer_knows_is_listed(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    title = add(client, record_body("Left Behind"))
    with app.state.database.write() as connection:
        connection.execute("UPDATE titles SET category = 'zz' WHERE id = ?", (title["id"],))
    reply = client.get("/api/v1/titles?category=zz")
    assert reply.status_code == 200, reply.text
    assert [item["name"] for item in reply.json()["items"]] == ["Left Behind"]
    assert code(client.get("/api/v1/titles?category=zz&filter=genre:Jazz"), 422) == (
        "category_required"
    )
    assert code(client.get("/api/v1/titles?category=zz&sort=label"), 422) == "unknown_sort"
    client.delete(f"/api/v1/titles/{title['id']}?version=1")
    assert code(client.get("/api/v1/titles?category=zz"), 422) == "unknown_category"


def test_home_still_answers_an_older_app(client: TestClient, account: Account) -> None:
    """1.2.0 left open against this server reads all three."""
    add(client, record_body())
    home = client.get("/api/v1/home").json()
    assert sorted(home) == ["counts", "recent", "wanted"]
    assert [item["name"] for item in home["recent"]] == ["Album One"]


def move(client: TestClient, copies: list[tuple[str, int]], location_id: str | None) -> Any:
    body = {
        "copies": [{"id": copy_id, "version": version} for copy_id, version in copies],
        "location_id": location_id,
    }
    return client.post("/api/v1/copies/move", json=body)


def in_location(client: TestClient, location_id: str) -> dict[str, Any]:
    response = client.get(f"/api/v1/copies?location_id={location_id}")
    assert response.status_code == 200, response.text
    found: dict[str, Any] = response.json()
    return found


def test_moving_copies_all_or_nothing(client: TestClient, account: Account) -> None:
    shelf = place(client, "Shelf")
    album = add(client, record_body(copies=[copy(), copy()]))
    stack = add(client, card_body())
    ids = [item["id"] for item in album["copies"] + stack["copies"]]
    stale = move(client, [(ids[0], 1), (ids[1], 9), (ids[2], 1)], shelf)
    assert code(stale, 409) == "stale_copies"
    assert stale.json()["detail"]["ids"] == [ids[1]]
    assert client.get("/api/v1/locations/counts").json() == {"none": 6}
    moved = move(client, [(copy_id, 1) for copy_id in ids], shelf)
    assert moved.status_code == 200, moved.text
    assert [item["version"] for item in moved.json()["copies"]] == [2, 2, 2]
    assert client.get("/api/v1/locations/counts").json() == {"none": 0, shelf: 6}
    listing = in_location(client, shelf)
    assert listing["total"] == 3
    names_listed = [item["title"]["name"] for item in listing["items"]]
    assert names_listed == ["Album One", "Album One", "Card One"]
    assert in_location(client, "none") == {"items": [], "total": 0}
    assert move(client, [(ids[0], 2)], None).status_code == 200
    assert in_location(client, "none")["total"] == 1
    assert code(move(client, [(ids[0], 3)], str(uuid4())), 422) == "unknown_location"
    assert code(move(client, [(str(uuid4()), 1)], None), 404) == "not_found"
    assert code(move(client, [(ids[0], 3), (ids[0], 3)], None), 422) == "repeated_copy"
    assert move(client, [], None).status_code == 422
