"""With 5,000 titles: adding, searching and a sync with nothing new stay quick.

Each measure is printed as ``TIME <what> median <ms> p95 <ms>``; CI keeps them.
"""

import json
import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict
from statistics import median
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.api.catalogue import NewTitle, write_title
from bowershelf.categories.contract import ImportRow
from bowershelf.import_jobs import MOST_ROWS
from bowershelf.lookups.contract import Found
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import Account, FakeClock
from tests.records import card_body, copy, record_body

MANY = 5000
# Enough that one bad moment of a runner, a few adds in under half a second, cannot decide
# the 95th percentile, while a slowdown of 6 % of them still does.
ADDS = 200


def fill(app: FastAPI, account: Account, clock: FakeClock) -> None:
    user = SignedInUser(account.user_id, "first", "First", True, 1, "")
    registry = app.state.registry
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        for number in range(MANY):
            details = {"artists": [f"Artist {number % 700}"], "label": f"Label {number % 90}"}
            body = record_body(f"Invented Album {number:05}", details=details)
            write_title(writer, registry, NewTitle.model_validate(body), "AUD")


def p95(taken: list[float]) -> float:
    return sorted(taken)[int(len(taken) * 0.95) - 1]


def timed(what: str, times: int, work: Callable[[int], None]) -> float:
    """The 95th percentile in milliseconds."""
    taken = []
    for turn in range(times):
        started = time.perf_counter()
        work(turn)
        taken.append((time.perf_counter() - started) * 1000)
    most = p95(taken)
    print(f"TIME {what} median {median(taken):.1f} p95 {most:.1f}")
    return most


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

    adding = timed("add a title with a copy", ADDS, add)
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


_OTHERS: dict[str, dict[str, Any]] = {
    "vinyl": {"artists": ["Artist One"]},
    "cd": {"artists": ["Artist One"]},
    "book": {"authors": ["Writer One"]},
    "video_game": {"platform": "Console One"},
    "board_game": {},
}


def fill_every_type(app: FastAPI, account: Account, clock: FakeClock) -> None:
    """5,000 cards and 50 of each other type, every name with one word in common."""
    user = SignedInUser(account.user_id, "first", "First", True, 1, "")
    registry = app.state.registry
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        for number in range(MANY):
            details = {"set_code": "inv", "collector_number": str(number)}
            body = card_body(f"Invented Card {number:05}", details=details)
            write_title(writer, registry, NewTitle.model_validate(body), "AUD")
        for category, details in _OTHERS.items():
            for number in range(50):
                body = record_body(
                    f"Invented {category} {number:02}",
                    category=category,
                    details=details,
                    copies=[copy()],
                )
                write_title(writer, registry, NewTitle.model_validate(body), "AUD")


def test_speed_of_home_a_type_and_a_search(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    fill_every_type(app, account, clock)

    def get(url: str) -> Any:
        response = client.get(f"/api/v1{url}")
        assert response.status_code == 200, response.text
        return response.json()

    def home(turn: int) -> None:
        assert len(get("/home")["counts"]) == 6

    def first_page(turn: int) -> None:
        page = get("/titles?category=magic&owned=true&offset=0&limit=100")
        assert page["total"] == MANY
        assert len(get("/recent?category=magic")["items"]) == 8

    def search(turn: int) -> None:
        groups = get("/search?q=invented")["groups"]
        assert sorted(group["total"] for group in groups) == [50] * 5 + [MANY]

    measures = (
        timed("home with 5,000 cards", 20, home),
        timed("a type's first page", 20, first_page),
        timed("a search of every type", 20, search),
    )
    assert all(taken < 300 for taken in measures), measures


def test_an_add_is_one_write(
    client: TestClient, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each wait for the disk that an add gains fails here, on any disk, however fast."""
    said: list[str] = []

    class Counted(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> sqlite3.Cursor:
            said.append(sql)
            return super().execute(sql, *args)

    connections = []
    connect = sqlite3.connect

    def counted_connect(*args: Any, **kwargs: Any) -> Any:
        connections.append(args)
        return connect(*args, factory=Counted, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", counted_connect)
    data = record_body("Added Once", copies=[copy(id=str(uuid4()))])
    entry = {"type": "title", "id": str(uuid4()), "data": data}
    response = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    )
    assert response.json()["results"][0]["status"] == "added", response.text
    assert said.count("BEGIN IMMEDIATE") == 1
    assert said.count("COMMIT") == 1
    # The session's read and the write.
    assert len(connections) == 2


def test_the_measure_still_sees_a_slowdown() -> None:
    assert p95([150.0] * 12 + [10.0] * 188) > 100
    assert p95([101.0] * ADDS) > 100
    assert p95([150.0] * 5 + [10.0] * 195) == 10


def test_speed_of_confirming_an_import_of_2000(
    app: FastAPI, client: TestClient, account: Account
) -> None:
    """The most an account's import can hold, all new, in one transaction."""
    spec = app.state.registry.get("board_game").accounts[0]
    job = str(uuid4())
    with app.state.database.write() as connection:
        connection.execute(
            "INSERT INTO import_jobs (id, user_id, category, importer, owner, state, content,"
            " changed_at) VALUES (?, ?, 'board_game', ?, 'shared', 'ready', 'invented', 0)",
            (job, account.user_id, spec.key),
        )
        for number in range(1, MOST_ROWS + 1):
            row = ImportRow(
                number,
                {},
                name=f"Invented {number}",
                row_key=f"bgg:{number}",
                like_key=f"base:{number}",
                quantity=1,
                wants=(str(number),),
            )
            details = {"bgg_id": number}
            found = Found(str(number), "", row.name, 1995, [], details)
            connection.execute(
                "INSERT INTO import_job_rows (job_id, line, ref, row, found)"
                " VALUES (?, ?, ?, ?, ?)",
                (job, number, str(number), json.dumps(asdict(row)), json.dumps(asdict(found))),
            )
    preview = client.get(f"/api/v1/imports/jobs/{job}/preview")
    assert preview.status_code == 200, preview.text
    body = {"digest": preview.json()["digest"], "add": list(range(1, MOST_ROWS + 1))}

    def confirm(turn: int) -> None:
        reply = client.post(f"/api/v1/imports/jobs/{job}/confirm", json=body)
        assert reply.status_code == 201, reply.text
        assert reply.json()["added"] == MOST_ROWS

    started = time.perf_counter()
    confirm(0)
    taken = time.perf_counter() - started
    print(f"TIME confirm an import of {MOST_ROWS} {taken * 1000:.0f}")
    assert taken < 30


def test_speed_of_picking(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    fill(app, account, clock)

    def titles(turn: int) -> None:
        reply = client.get("/api/v1/pick/titles?category=vinyl")
        assert len(reply.json()["ids"]) == MANY, reply.text

    def offers(turn: int) -> None:
        reply = client.get("/api/v1/pick/offers?category=vinyl")
        assert reply.json()["owners"] == ["shared"], reply.text

    measures = (
        timed("which of 5,000 titles can be picked", 20, titles),
        timed("what 5,000 titles offer to narrow by", 20, offers),
    )
    assert all(taken < 300 for taken in measures), measures
