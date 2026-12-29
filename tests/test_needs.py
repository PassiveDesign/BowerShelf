"""The lists of saved barcodes and possible duplicates."""

from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import Account
from tests.records import EAN13, add, copy, record_body
from tests.test_additions import a_copy, a_scan, a_title, feed, send
from tests.test_bin import HEADER, delete, restore


def listed(client: TestClient, what: str) -> list[dict[str, Any]]:
    response = client.get(f"/api/v1/{what}")
    assert response.status_code == 200, response.text
    items: list[dict[str, Any]] = response.json()["items"]
    return items


def test_a_scan_is_listed_dismissed_and_brought_back(client: TestClient, account: Account) -> None:
    scan = a_scan(owner=account.user_id)
    send(client, account.user_id, scan)
    [item] = listed(client, "scans")
    assert (item["id"], item["user_id"], item["code"]) == (scan["id"], account.user_id, EAN13)
    assert (item["owner"], item["note"], item["title_id"]) == (account.user_id, "Shop", None)
    assert item["version"] == 1 and item["created_at"]

    stale = client.delete(f"/api/v1/scans/{scan['id']}?version=2")
    assert stale.status_code == 409, stale.text
    response = client.delete(f"/api/v1/scans/{scan['id']}?version=1")
    assert response.status_code == 204, response.text
    assert listed(client, "scans") == []
    assert (feed(client)[-1]["type"], feed(client)[-1]["op"]) == ("scan", "delete")
    assert restore(client, response.headers[HEADER]).status_code == 200
    assert [item["id"] for item in listed(client, "scans")] == [scan["id"]]


def test_keep_both_takes_the_flag_and_touches_nothing_else(
    client: TestClient, account: Account
) -> None:
    theirs = add(client, record_body(copies=[copy()]))
    mine = a_title()
    send(client, account.user_id, mine)
    queued = a_copy(theirs["id"], seen=[])
    send(client, account.user_id, queued)
    by_kind = {item["kind"]: item for item in listed(client, "duplicates")}
    assert by_kind["title"]["first"] == {
        "id": theirs["id"],
        "title_id": theirs["id"],
        "name": "Album One",
        "category": "vinyl",
        "owner": None,
    }
    assert by_kind["title"]["second"]["id"] == mine["id"]
    assert by_kind["copy"]["second"] == {
        "id": queued["id"],
        "title_id": theirs["id"],
        "name": "Album One",
        "category": "vinyl",
        "owner": "shared",
    }
    assert [item["type"] for item in feed(client)].count("duplicate") == 2

    before = client.get(f"/api/v1/titles/{theirs['id']}").json()
    flag = by_kind["title"]
    assert client.delete(f"/api/v1/duplicates/{flag['id']}?version=2").status_code == 409
    assert client.delete(f"/api/v1/duplicates/{flag['id']}?version=1").status_code == 204
    assert [item["kind"] for item in listed(client, "duplicates")] == ["copy"]
    assert client.get(f"/api/v1/titles/{theirs['id']}").json() == before
    assert client.get(f"/api/v1/titles/{mine['id']}").status_code == 200
    assert client.get("/api/v1/bin").json()["total"] == 0


def test_a_flag_is_hidden_while_one_record_is_in_the_bin(
    client: TestClient, account: Account
) -> None:
    add(client, record_body())
    mine = a_title()
    send(client, account.user_id, mine)
    assert len(listed(client, "duplicates")) == 1
    deletion_id = delete(client, f"titles/{mine['id']}")
    assert listed(client, "duplicates") == []
    assert restore(client, deletion_id).status_code == 200
    assert len(listed(client, "duplicates")) == 1
