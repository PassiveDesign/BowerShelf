"""Adding offline (hard problems 4 and 9): sent twice or cut off, each thing is added once."""

from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import bin as deleted_things
from bowershelf.writer import Writer
from tests.conftest import PASSPHRASE, Account, FakeClock
from tests.records import EAN13, add, copy, record_body
from tests.test_bin import delete, place, restore
from tests.test_wishlist import Other, other

__all__ = ["other"]


def new_id() -> str:
    return str(uuid4())


def entry(kind: str, data: dict[str, Any], record_id: str | None = None) -> dict[str, Any]:
    return {"type": kind, "id": record_id or new_id(), "data": data}


def a_title(name: str = "Album One", **fields: Any) -> dict[str, Any]:
    body = record_body(name, **{"copies": [copy(id=new_id())], **fields})
    return entry("title", body)


def a_copy(title_id: str, **fields: Any) -> dict[str, Any]:
    return entry("copy", {"title_id": title_id, "owner": "shared", **fields})


def a_wish(title_id: str, **fields: Any) -> dict[str, Any]:
    return entry("wishlist", {"title_id": title_id, **fields})


def a_scan(**fields: Any) -> dict[str, Any]:
    return entry("scan", {"code": EAN13, "owner": "shared", "note": "Shop", **fields})


def send(client: TestClient, user_id: str, *entries: dict[str, Any]) -> list[dict[str, Any]]:
    body = {"user_id": user_id, "entries": list(entries)}
    response = client.post("/api/v1/sync/additions", json=body)
    assert response.status_code == 200, response.text
    results: list[dict[str, Any]] = response.json()["results"]
    assert [item["id"] for item in results] == [item["id"] for item in entries]
    return results


def statuses(results: list[dict[str, Any]]) -> list[str]:
    return [item["status"] for item in results]


def feed(client: TestClient) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = client.get("/api/v1/sync?limit=500").json()["changes"]
    return changes


def counts(app: FastAPI) -> dict[str, int]:
    with app.state.database.read() as connection:
        return {
            table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
            for table in ("titles", "copies", "wishlist_entries", "scans", "history")
        }


def flags(app: FastAPI) -> list[tuple[str, str, str]]:
    with app.state.database.read() as connection:
        return [
            (row["kind"], row["first_id"], row["second_id"])
            for row in connection.execute("SELECT * FROM duplicates WHERE deleted_at IS NULL")
        ]


def test_a_queue_sent_twice_adds_each_thing_once(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    first = a_title("One")
    wanted = a_title("Two", copies=[], wishlist={"id": new_id()})
    queue = [first, wanted, a_copy(first["id"]), a_wish(first["id"]), a_scan()]
    assert statuses(send(client, account.user_id, *queue)) == ["added"] * 5
    before = (counts(app), feed(client), flags(app))
    assert before[0]["titles"] == 2 and before[0]["copies"] == 2
    assert before[0]["wishlist_entries"] == 2 and before[0]["scans"] == 1
    assert statuses(send(client, account.user_id, *queue)) == ["already"] * 5
    assert (counts(app), feed(client), flags(app)) == before


def test_a_queue_cut_off_half_way_finishes_on_the_next_try(
    client: TestClient, app: FastAPI, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue = [a_title(name) for name in ("One", "Two", "Three", "Four", "Five")]
    # Only the first two arrive: the line drops.
    assert statuses(send(client, account.user_id, *queue[:2])) == ["added"] * 2
    create = Writer.create

    def fails(writer: Writer, kind: Any, new: dict[str, Any]) -> None:
        if kind == "copy" and new["id"] == queue[2]["data"]["copies"][0]["id"]:
            raise RuntimeError("the disk is full")
        create(writer, kind, new)

    with monkeypatch.context() as patched:
        patched.setattr(Writer, "create", fails)
        results = send(client, account.user_id, *queue)
    assert statuses(results) == ["already", "already", "failed", "added", "added"]
    # Nothing of the failed entry stayed, its title included.
    assert counts(app)["titles"] == 4
    assert statuses(send(client, account.user_id, *queue)) == [
        "already",
        "already",
        "added",
        "already",
        "already",
    ]
    assert counts(app)["titles"] == 5 and counts(app)["copies"] == 5


def test_a_resend_is_known_after_deletion_and_purge(
    client: TestClient, app: FastAPI, clock: FakeClock, account: Account
) -> None:
    location = place(client)
    title = a_title(copies=[copy(id=new_id(), location_id=location)])
    queue = [title, a_copy(title["id"]), a_wish(title["id"]), a_scan()]
    assert statuses(send(client, account.user_id, *queue)) == ["added"] * 4
    delete(client, f"titles/{title['id']}")
    delete(client, f"locations/{location}")
    assert statuses(send(client, account.user_id, *queue)) == ["already"] * 4
    clock.advance(days=31)
    deleted_things.purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    again = {"username": "first", "password": PASSPHRASE}
    signed = client.post("/api/v1/session", json=again)
    assert signed.status_code == 200
    assert statuses(send(client, account.user_id, *queue)) == ["already"] * 4
    assert counts(app)["titles"] == 0 and counts(app)["copies"] == 0


def test_a_record_from_the_older_routes_is_known(client: TestClient, account: Account) -> None:
    title_id, copy_id, second, wish = new_id(), new_id(), new_id(), new_id()
    add(client, record_body(id=title_id, copies=[copy(id=copy_id)]))
    body = {"id": second, "title_id": title_id, "owner": "shared"}
    assert client.post("/api/v1/copies", json=body).status_code == 201
    body = {"id": wish, "title_id": title_id}
    assert client.post("/api/v1/wishlist", json=body).status_code == 201
    results = send(
        client,
        account.user_id,
        {**a_title(), "id": title_id},
        {**a_copy(title_id), "id": second},
        {**a_copy(title_id), "id": copy_id},
        {**a_wish(title_id), "id": wish},
    )
    assert statuses(results) == ["already"] * 4


def test_the_same_thing_added_meanwhile_is_kept_and_flagged(
    client: TestClient, app: FastAPI, account: Account, other: Other, clock: FakeClock
) -> None:
    theirs = add(other.client, record_body())
    clock.advance(minutes=1)
    mine = a_title()
    [result] = send(client, account.user_id, mine)
    assert (result["status"], result["possible_duplicates"]) == ("added", [theirs["id"]])
    assert flags(app) == [("title", theirs["id"], mine["id"])]
    for title_id in (theirs["id"], mine["id"]):
        kept = client.get(f"/api/v1/titles/{title_id}").json()
        assert (kept["name"], kept["version"], len(kept["copies"])) == ("Album One", 1, 1)

    # A copy: the phone knew one, and another was added at home since.
    known = theirs["copies"][0]["id"]
    body = {"title_id": theirs["id"], "owner": "shared"}
    home = other.client.post("/api/v1/copies", json=body).json()["id"]
    queued = a_copy(theirs["id"], seen=[known])
    [result] = send(client, account.user_id, queued)
    assert result["possible_duplicates"] == [home]
    assert ("copy", home, queued["id"]) in flags(app)
    assert len(client.get(f"/api/v1/titles/{theirs['id']}").json()["copies"]) == 3
    # Another owner's copy is not the same thing, and without "seen" nothing is checked.
    mine_only = a_copy(theirs["id"], owner=account.user_id, seen=[])
    for quiet in (mine_only, a_copy(theirs["id"])):
        [result] = send(client, account.user_id, quiet)
        assert result["possible_duplicates"] == []
    assert len(flags(app)) == 2


def test_one_bad_entry_does_not_stop_the_others(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    bad_code = a_title(barcodes=["123"])
    unknown = entry("boat", {})
    no_id = a_title(copies=[copy()])
    bad_details = a_title(details={"discs": 0})
    extra = a_title()
    extra["data"]["nonsense"] = 1
    good = a_title("Good")
    results = send(client, account.user_id, bad_code, unknown, no_id, bad_details, extra, good)
    assert statuses(results) == ["refused"] * 5 + ["added"]
    assert [item["code"] for item in results[:5]] == [
        "bad_barcode",
        "unknown_type",
        "id_required",
        "invalid_details",
        "invalid",
    ]
    assert results[3]["errors"][0]["field"] == "discs"
    assert results[4]["errors"][0]["field"] == "nonsense"
    assert counts(app)["titles"] == 1 and counts(app)["copies"] == 1


def test_only_the_person_who_queued_it_can_send_it(
    client: TestClient, app: FastAPI, account: Account, other: Other
) -> None:
    before = counts(app)
    body = {"user_id": account.user_id, "entries": [a_title()]}
    response = other.client.post("/api/v1/sync/additions", json=body)
    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "wrong_person"
    assert counts(app) == before


def test_a_location_that_is_gone_is_left_off(client: TestClient, account: Account) -> None:
    location = place(client)
    delete(client, f"locations/{location}")
    copies = [copy(id=new_id(), location_id=location), copy(id=new_id(), location_id=new_id())]
    title = a_title(copies=copies)
    results = send(client, account.user_id, title, a_copy(title["id"], location_id=location))
    assert [item["notes"] for item in results] == [["location_gone"]] * 2
    kept = client.get(f"/api/v1/titles/{title['id']}").json()["copies"]
    assert [item["location_id"] for item in kept] == [None] * 3


def test_a_copy_of_a_deleted_title_works_after_a_restore(
    client: TestClient, account: Account
) -> None:
    title = add(client, record_body())
    deletion_id = delete(client, f"titles/{title['id']}")
    queued = a_copy(title["id"])
    [result] = send(client, account.user_id, queued)
    assert (result["status"], result["code"]) == ("refused", "not_found")
    assert restore(client, deletion_id).status_code == 200
    assert statuses(send(client, account.user_id, queued)) == ["added"]


def test_a_copy_waits_for_its_title(
    client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = a_title(barcodes=["123"])
    results = send(client, account.user_id, refused, a_copy(refused["id"]))
    assert statuses(results) == ["refused", "failed"]

    broken = a_title("Broken")
    create = Writer.create

    def fails(writer: Writer, kind: Any, new: dict[str, Any]) -> None:
        if kind == "title":
            raise RuntimeError("no")
        create(writer, kind, new)

    with monkeypatch.context() as patched:
        patched.setattr(Writer, "create", fails)
        queue = [broken, a_copy(broken["id"].upper()), a_wish(broken["id"])]
        assert statuses(send(client, account.user_id, *queue)) == ["failed"] * 3
    assert statuses(send(client, account.user_id, *queue)) == ["added"] * 3


def test_a_second_wish_is_refused(client: TestClient, account: Account) -> None:
    title = a_title(copies=[], wishlist={"id": new_id()})
    results = send(client, account.user_id, title, a_wish(title["id"]))
    assert (results[1]["status"], results[1]["code"]) == ("refused", "already_on_list")


def test_adding_clears_the_saved_scan_with_it(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    scan = a_scan(owner=account.user_id)
    send(client, account.user_id, scan)
    refused = a_title(barcodes=["123"], copies=[copy(id=new_id())])
    refused["data"]["scan_id"] = scan["id"]
    send(client, account.user_id, refused)
    assert [item["op"] for item in feed(client) if item["id"] == scan["id"]] == ["upsert"]

    title = a_title(barcodes=[EAN13])
    title["data"]["scan_id"] = scan["id"]
    assert statuses(send(client, account.user_id, title)) == ["added"]
    assert [item["op"] for item in feed(client) if item["id"] == scan["id"]] == [
        "upsert",
        "delete",
    ]
    with app.state.database.read() as connection:
        row = connection.execute("SELECT * FROM scans").fetchone()
    assert row["title_id"] == title["id"] and row["deleted_at"] is not None
    assert client.get("/api/v1/bin").json()["total"] == 0
    # The scan is gone: what names it is still added.
    second = a_copy(title["id"], scan_id=scan["id"])
    third = a_wish(title["id"], scan_id=new_id())
    assert statuses(send(client, account.user_id, second, third)) == ["added"] * 2


def test_the_limits(client: TestClient, account: Account) -> None:
    for entries in ([], [a_scan() for _ in range(101)]):
        body = {"user_id": account.user_id, "entries": entries}
        assert client.post("/api/v1/sync/additions", json=body).status_code == 422
    title = add(client, record_body())
    queued = a_copy(title["id"], seen=[new_id() for _ in range(1001)])
    [result] = send(client, account.user_id, queued)
    assert (result["status"], result["errors"][0]["field"]) == ("refused", "seen")
