"""Hard problem 8: two edits at once."""

import threading
from dataclasses import dataclass
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from tests.conftest import PASSPHRASE, Account, FakeClock, make_client
from tests.records import add, copy, record_body


@dataclass
class Kind:
    name: str  # as in history
    path: str
    field: str
    original: str
    first: str
    second: str


KINDS = [
    Kind("title", "titles", "name", "Album One", "Mine", "Theirs"),
    Kind("copy", "copies", "notes", "Original", "Mine", "Theirs"),
    Kind("location", "locations", "name", "Shelf", "Mine", "Theirs"),
]


@pytest.fixture(params=KINDS, ids=lambda kind: kind.name)
def kind(request: pytest.FixtureRequest) -> Kind:
    chosen: Kind = request.param
    return chosen


def make(client: TestClient, kind: Kind) -> str:
    if kind.name == "location":
        return str(client.post("/api/v1/locations", json={"name": kind.original}).json()["id"])
    created = add(client, record_body(copies=[copy(notes="Original"), copy()]))
    if kind.name == "title":
        return str(created["id"])
    return str(next(c["id"] for c in created["copies"] if c["notes"] == "Original"))


def save(client: TestClient, kind: Kind, record_id: str, version: int, value: str) -> Any:
    return client.patch(
        f"/api/v1/{kind.path}/{record_id}",
        json={"version": version, "changes": {kind.field: value}},
    )


def written(app: FastAPI) -> list[list[tuple[Any, ...]]]:
    with app.state.database.read() as connection:
        return [
            [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in ("titles", "copies", "locations", "changes", "history")
        ]


def test_stale_save_is_refused_with_both_values(
    client: TestClient, app: FastAPI, account: Account, kind: Kind
) -> None:
    record_id = make(client, kind)
    assert save(client, kind, record_id, 1, kind.first).status_code == 200
    before = written(app)
    refused = save(client, kind, record_id, 1, kind.second)
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert detail["code"] == "stale_version"
    assert detail["current"][kind.field] == kind.first
    assert detail["current"]["version"] == 2
    assert detail["yours"] == {kind.field: kind.second}
    assert detail["conflicts"] == [
        {"field": kind.field, "current": kind.first, "yours": kind.second}
    ]
    assert written(app) == before


def test_stale_delete_is_refused(
    client: TestClient, app: FastAPI, account: Account, kind: Kind
) -> None:
    record_id = make(client, kind)
    save(client, kind, record_id, 1, kind.first)
    before = written(app)
    refused = client.delete(f"/api/v1/{kind.path}/{record_id}?version=1")
    assert refused.status_code == 409
    detail = refused.json()["detail"]
    assert (detail["code"], detail["yours"], detail["conflicts"]) == ("stale_version", {}, [])
    assert detail["current"][kind.field] == kind.first
    assert written(app) == before


def test_editing_something_deleted_meanwhile_is_stale(
    client: TestClient, account: Account, kind: Kind
) -> None:
    record_id = make(client, kind)
    assert client.delete(f"/api/v1/{kind.path}/{record_id}?version=1").status_code == 204
    refused = save(client, kind, record_id, 1, kind.second)
    assert refused.status_code == 409
    assert refused.json()["detail"]["current"]["deleted_at"] is not None
    assert save(client, kind, record_id, 2, kind.second).status_code == 404


def test_two_saves_at_once(client: TestClient, app: FastAPI, account: Account, kind: Kind) -> None:
    record_id = make(client, kind)
    clients = [make_client(app), make_client(app)]
    for other in clients:
        other.post("/api/v1/session", json={"username": "first", "password": PASSPHRASE})
    for attempt in range(1, 11):
        barrier = threading.Barrier(2, timeout=10)
        statuses: list[int] = []

        def run(
            other: TestClient,
            value: str,
            version: int,
            gate: threading.Barrier,
            results: list[int],
        ) -> None:
            gate.wait()
            results.append(save(other, kind, record_id, version, value).status_code)

        threads = [
            threading.Thread(
                target=run,
                args=(other, f"{value} {attempt}", attempt, barrier, statuses),
            )
            for other, value in zip(clients, (kind.first, kind.second), strict=True)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert sorted(statuses) == [200, 409]


def test_history_says_who_when_old_and_new(
    client: TestClient, account: Account, clock: FakeClock, kind: Kind
) -> None:
    record_id = make(client, kind)
    clock.advance(minutes=1)
    save(client, kind, record_id, 1, kind.first)
    clock.advance(minutes=1)
    assert client.delete(f"/api/v1/{kind.path}/{record_id}?version=2").status_code == 204
    entries = client.get(f"/api/v1/history/{kind.name}/{record_id}").json()
    assert [(e["action"], e["version"], e["at"]) for e in entries] == [
        ("delete", 3, "2026-01-01T12:02:00Z"),
        ("update", 2, "2026-01-01T12:01:00Z"),
        ("create", 1, "2026-01-01T12:00:00Z"),
    ]
    assert {e["user_id"] for e in entries} == {account.user_id}
    deleted, updated, created = (entry["fields"] for entry in entries)
    assert created[kind.field] == {"old": None, "new": kind.original}
    assert updated[kind.field] == {"old": kind.original, "new": kind.first}
    assert deleted[kind.field] == {"old": kind.first, "new": None}


def test_partial_details_edit_leaves_other_keys(client: TestClient, account: Account) -> None:
    created = add(client, record_body())
    path = f"/api/v1/titles/{created['id']}"
    saved = client.patch(
        path, json={"version": 1, "changes": {"details": {"country": "Nowhere"}}}
    ).json()
    assert saved["details"] == {
        "artists": ["Artist One"],
        "label": "Label One",
        "country": "Nowhere",
    }
    cleared = client.patch(
        path, json={"version": 2, "changes": {"details": {"label": None}}}
    ).json()
    assert cleared["details"] == {"artists": ["Artist One"], "country": "Nowhere"}
    stale = client.patch(
        path, json={"version": 2, "changes": {"details": {"country": "Elsewhere"}}}
    ).json()["detail"]
    assert stale["conflicts"] == [
        {"field": "details.country", "current": "Nowhere", "yours": "Elsewhere"}
    ]
    entry = client.get(f"/api/v1/history/title/{created['id']}").json()[0]
    assert entry["fields"]["details.label"] == {"old": "Label One", "new": None}
    assert "details.artists" not in entry["fields"]
