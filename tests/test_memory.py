"""What a barcode turned out to be is kept, and a scan of it asks nobody."""

from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import bin as deleted_things
from bowershelf import memory
from bowershelf.config import Settings
from tests.conftest import Account, FakeClock
from tests.records import EAN13, UPCA, add, record_body


def recalled(app: FastAPI, code: str) -> list[dict[str, object]]:
    with app.state.database.read() as connection:
        return memory.recall(connection, code)


def test_written_on_add_and_edit_and_forgotten_with_the_barcode(
    client: TestClient, account: Account, app: FastAPI
) -> None:
    body = record_body(barcodes=[EAN13])
    body["details"]["discogs_id"] = 7
    title = add(client, body)
    assert recalled(app, EAN13) == [
        {
            "category": "vinyl",
            "name": "Album One",
            "lookup": "discogs",
            "ref": "7",
            "title_id": title["id"],
        }
    ]
    path = f"/api/v1/titles/{title['id']}"
    renamed = client.patch(path, json={"version": 1, "changes": {"name": "Album Two"}})
    assert renamed.status_code == 200, renamed.text
    assert [item["name"] for item in recalled(app, EAN13)] == ["Album Two"]
    client.patch(path, json={"version": 2, "changes": {"barcodes": []}})
    assert recalled(app, EAN13) == []


def test_written_on_an_offline_addition(client: TestClient, account: Account, app: FastAPI) -> None:
    data = {**record_body(barcodes=[UPCA]), "copies": []}
    data["wishlist"] = {"id": "33333333-3333-4333-8333-333333333333"}
    entry = {"type": "title", "id": "22222222-2222-4222-8222-222222222222", "data": data}
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    )
    assert reply.json()["results"][0]["status"] == "added", reply.text
    assert [item["name"] for item in recalled(app, "0" + UPCA)] == ["Album One"]


def test_kept_after_delete_and_purge(
    client: TestClient, account: Account, app: FastAPI, settings: Settings, clock: FakeClock
) -> None:
    title = add(client, record_body(barcodes=[EAN13]))
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    [kept] = recalled(app, EAN13)
    assert (kept["name"], kept["title_id"]) == ("Album One", None)
    state = app.state
    later = clock.now() + timedelta(days=31)
    deleted_things.purge(state.database, state.photos, state.covers.files, later)
    assert [item["name"] for item in recalled(app, EAN13)] == ["Album One"]


def test_two_titles_for_one_code_newest_first(
    client: TestClient, account: Account, app: FastAPI, clock: FakeClock
) -> None:
    add(client, record_body("Album One", barcodes=[EAN13]))
    clock.advance(seconds=5)
    add(client, record_body("Album Two", barcodes=[EAN13]))
    assert [item["name"] for item in recalled(app, EAN13)] == ["Album Two", "Album One"]


def test_titles_from_before_are_remembered_at_start(
    client: TestClient, account: Account, app: FastAPI, tmp_path: Path
) -> None:
    add(client, record_body(barcodes=[EAN13]))
    with app.state.database.write() as connection:
        connection.execute("DELETE FROM barcode_memory")
    memory.fill_missing(app.state.database, app.state.registry)
    assert [item["name"] for item in recalled(app, EAN13)] == ["Album One"]
