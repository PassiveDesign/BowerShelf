"""With 5,000 titles: adding, searching and a sync with nothing new stay quick.

Each measure is printed as ``TIME <what> median <ms> p95 <ms>``; CI keeps them.
"""

import time
from collections.abc import Callable
from statistics import median
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.api.catalogue import NewTitle, write_title
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import Account, FakeClock
from tests.records import copy, record_body

MANY = 5000


def fill(app: FastAPI, account: Account, clock: FakeClock) -> None:
    user = SignedInUser(account.user_id, "first", "First", True, 1, "")
    registry = app.state.registry
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        for number in range(MANY):
            details = {"artists": [f"Artist {number % 700}"], "label": f"Label {number % 90}"}
            body = record_body(f"Invented Album {number:05}", details=details)
            write_title(writer, registry, NewTitle.model_validate(body), "AUD")


def timed(what: str, times: int, work: Callable[[int], None]) -> float:
    """The 95th percentile in milliseconds."""
    taken = []
    for turn in range(times):
        started = time.perf_counter()
        work(turn)
        taken.append((time.perf_counter() - started) * 1000)
    taken.sort()
    p95 = taken[int(len(taken) * 0.95) - 1]
    print(f"TIME {what} median {median(taken):.1f} p95 {p95:.1f}")
    return p95


def test_speed_with_5000_titles(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    fill(app, account, clock)

    def add(turn: int) -> None:
        data = record_body(f"Added Later {turn}", copies=[copy(id=str(uuid4()))])
        entry = {"type": "title", "id": str(uuid4()), "data": data}
        response = client.post(
            "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
        )
        assert response.json()["results"][0]["status"] == "added", response.text

    def search(turn: int) -> None:
        response = client.get(f"/api/v1/titles?q=album+{turn:03}&limit=50")
        assert response.status_code == 200, response.text

    adding = timed("add a title with a copy", 40, add)
    searching = timed("search", 20, search)

    with app.state.database.read() as connection:
        feed = connection.execute("SELECT value FROM meta WHERE key = 'feed_id'").fetchone()[0]
        last = connection.execute("SELECT MAX(seq) FROM changes").fetchone()[0]

    def sync(turn: int) -> None:
        reply = client.get(f"/api/v1/sync?since={feed}:{last}").json()
        assert reply["changes"] == []

    timed("sync with nothing new", 5, sync)
    assert adding < 100
    assert searching < 300
