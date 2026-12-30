"""Titles that were there before: looked for once, politely and never in the way."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.config import Settings
from bowershelf.db import Database
from tests.conftest import FakeClock, FakeVendors, claim, make_client
from tests.records import add, card_body, record_body
from tests.test_covers import (
    API,
    MB,
    answer,
    archive,
    cover_of,
    jobs,
    jpeg,
    musicbrainz,
    rows,
    step,
    vinyl,
)
from tests.test_photos import picture, upload
from tests.test_saved_covers import (
    BGG,
    BOTH,
    GEEKDO,
    KEY,
    OL,
    OL_COVERS,
    XML,
    book,
    book_picture,
    edition,
    game,
    make_app,
    sign_in,
    thing,
)
from tests.vendor_replies import discogs_release


class Shelf:
    """One folder, started again and again."""

    def __init__(self, folder: Path, clock: FakeClock, vendors: FakeVendors) -> None:
        self.folder, self.clock, self.vendors = folder, clock, vendors
        self.claimed = False
        self.pictures: list[tuple[str, float]] = []  # path, when
        self.asked: list[tuple[list[int], float]] = []  # ids, when

    def settings(self, words: tuple[str, ...]) -> Settings:
        keys = {KEY: "invented-token"}
        return Settings(config_dir=self.folder, lookup_keys=keys, store_covers=words)

    @contextmanager
    def start(self, words: tuple[str, ...] = BOTH) -> Iterator[tuple[TestClient, FastAPI]]:
        app = make_app(self.settings(words), self.clock, self.vendors)
        with make_client(app) as client:
            if self.claimed:
                sign_in(client)
            else:
                claim(client, app)
                self.claimed = True
            yield client, app

    def jobs(self) -> list[tuple[Any, ...]]:
        return jobs(self.settings(()))

    def rows(self, sql: str) -> list[tuple[Any, ...]]:
        return rows(self.settings(()), sql)

    def sql(self, statement: str, *values: object) -> None:
        with Database(self.folder / "bowershelf.db").write() as connection:
            connection.execute(statement, values)

    def state(self, title: dict[str, Any]) -> list[tuple[Any, ...]]:
        return [
            (state, attempts)
            for title_id, state, attempts in self.rows(
                "SELECT title_id, state, attempts FROM cover_jobs"
            )
            if title_id == title["id"]
        ]

    def games(self, count: int) -> None:
        """BoardGameGeek knows these, each with a picture of its own."""

        def about(request: httpx2.Request) -> httpx2.Response:
            numbers = [int(n) for n in request.url.params["id"].split(",")]
            self.asked.append((numbers, self.clock.now().timestamp()))
            items = "".join(
                thing(n, image=f"https://{GEEKDO}/{n}.jpg").partition("<items>")[2][
                    : -len("</items>")
                ]
                for n in numbers
            )
            xml = f'<?xml version="1.0" encoding="utf-8"?><items>{items}</items>'
            return httpx2.Response(200, text=xml, headers=XML)

        def shown(request: httpx2.Request) -> httpx2.Response:
            self.pictures.append((request.url.path, self.clock.now().timestamp()))
            return answer(PICTURE)

        self.vendors.register("GET", BGG, "/xmlapi2/thing", about)
        for number in range(1, count + 1):
            self.vendors.register("GET", GEEKDO, f"/{number}.jpg", shown)


PICTURE = jpeg()


@pytest.fixture
def shelf(tmp_path: Path, clock: FakeClock, vendors: FakeVendors) -> Shelf:
    return Shelf(tmp_path, clock, vendors)


def drain(app: FastAPI) -> int:
    done = 0
    while step(app):
        done += 1
    return done


def gaps(times: list[float]) -> list[float]:
    return [later - earlier for earlier, later in zip(times, times[1:], strict=False)]


def add_games(client: TestClient, count: int) -> list[dict[str, Any]]:
    return [game(client, n, f"Tableau {n}") for n in range(1, count + 1)]


# --- Once each ---


def test_records_that_found_nothing_are_queued_once(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start() as (client, app):
        archive(vendors)
        pictured = vinyl(client, 1, "Pictured")
        drain(app)
        nothing = vinyl(client, 2, "Nothing")
        failed = vinyl(client, 3, "Failed")
        by_hand = add(client, record_body("By hand"))
        shelf.sql("UPDATE cover_jobs SET state = 'none' WHERE title_id = ?", nothing["id"])
        shelf.sql("UPDATE cover_jobs SET state = 'failed' WHERE title_id = ?", failed["id"])
    shelf.sql("DELETE FROM cover_backlog")  # as version 1.1.0 left it
    with shelf.start() as (client, app):
        assert shelf.state(nothing) == [("waiting", 0)]
        assert shelf.state(failed) == [("waiting", 0)]  # fewer tries than this version gives
        assert shelf.state(pictured) == shelf.state(by_hand) == []
        musicbrainz(vendors)
        vendors.json(API, "/releases/2", discogs_release(2))
        vendors.json(API, "/releases/3", discogs_release(3))
        drain(app)
        assert shelf.state(nothing) == [("none", 0)]
    with shelf.start():
        assert shelf.state(nothing) == [("none", 0)]


def test_switching_on_queues_books_and_games_once(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start(()) as (client, _):
        made = [book(client), game(client)]
        add(
            client,
            record_body("By hand", category="book", details={}, copies=[{"owner": "shared"}]),
        )
        assert shelf.jobs() == [] and vendors.calls == []
    with shelf.start() as (client, app):
        assert shelf.jobs() == [("waiting", 0)] * 2
        assert shelf.rows("SELECT DISTINCT created_at FROM cover_jobs") == [(0,)]
        edition(vendors)
        book_picture(vendors)
        shelf.games(13)
        drain(app)
        assert all(cover_of(client, title) is not None for title in made)
    with shelf.start():
        assert shelf.jobs() == []


def test_a_second_start_makes_no_call(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start(()) as (client, _):
        add_games(client, 3)
    shelf.games(3)
    with shelf.start() as (client, app):
        drain(app)
    made = len(vendors.calls)
    with shelf.start() as (client, app):
        assert drain(app) == 0
    assert len(vendors.calls) == made


def test_a_restart_half_way(shelf: Shelf) -> None:
    with shelf.start(()) as (client, _):
        add_games(client, 45)
    shelf.games(45)
    with shelf.start() as (client, app):
        for _ in range(10):
            assert step(app)
    assert len(shelf.jobs()) == 35
    with shelf.start() as (client, app):
        assert drain(app) == 35
    assert shelf.jobs() == []
    assert sorted(path for path, _ in shelf.pictures) == sorted(f"/{n}.jpg" for n in range(1, 46))


def test_on_off_on(shelf: Shelf) -> None:
    with shelf.start(()) as (client, _):
        add_games(client, 3)
    shelf.games(3)
    with shelf.start() as (client, app):
        assert step(app)
    with shelf.start(()) as (client, app):
        assert shelf.jobs() == [] and drain(app) == 0
        assert shelf.rows("SELECT * FROM cover_backlog WHERE category = 'board_game'") == []
    with shelf.start() as (client, app):
        assert shelf.jobs() == [("waiting", 0)] * 2
        assert drain(app) == 2
    assert len(shelf.pictures) == 3


def test_a_chosen_photo_and_a_removed_cover_are_left_alone(shelf: Shelf) -> None:
    with shelf.start(()) as (client, _):
        chosen, removed, gone, plain = add_games(client, 4)
        photo = upload(client, chosen["copies"][0]["id"], picture()).json()["id"]
        path = f"/api/v1/titles/{chosen['id']}"
        reply = client.patch(path, json={"version": 1, "changes": {"cover_photo_id": photo}})
        assert reply.status_code == 200, reply.text
        assert client.delete(f"/api/v1/titles/{gone['id']}?version=1").status_code == 204
        shelf.sql(
            "INSERT INTO cover_refusals SELECT ?, 'bgg', id, 'then' FROM users", removed["id"]
        )
    with shelf.start():
        assert shelf.rows("SELECT title_id FROM cover_jobs") == [(plain["id"],)]


def test_cards_are_not_queued(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start() as (client, _):
        details = {"set_code": "abc", "collector_number": "1", "scryfall_id": CARD}
        add(client, card_body(details=details))
        shelf.sql("UPDATE cover_jobs SET state = 'none'")
    shelf.sql("DELETE FROM cover_backlog")
    with shelf.start():
        assert shelf.jobs() == [("none", 0)]
    assert vendors.calls == []


CARD = "00000000-0000-4000-8000-000000000001"


def test_a_new_installation_queues_nothing(shelf: Shelf) -> None:
    with shelf.start():
        assert shelf.jobs() == []
        assert shelf.rows("SELECT category, route FROM cover_backlog ORDER BY category") == [
            ("board_game", 1),
            ("book", 1),
            ("cd", 2),
            ("vinyl", 2),
        ]


# --- What an earlier version gave up on ---

GIVE_UP = "UPDATE cover_jobs SET state = 'failed', attempts = ? WHERE title_id = ?"
ROUTES = "SELECT category, route FROM cover_backlog WHERE category IN ('book', 'vinyl')"


def test_what_1_3_0_gave_up_on_is_tried_once_more(shelf: Shelf) -> None:
    with shelf.start() as (client, _):
        details = {"set_code": "abc", "collector_number": "1", "scryfall_id": CARD}
        made = [vinyl(client), add(client, card_body(details=details)), book(client)]
        for title in made:
            shelf.sql(GIVE_UP, 6, title["id"])
    # As 1.3.0 leaves it: everything has been looked through.
    assert sorted(shelf.rows(ROUTES)) == [("book", 1), ("vinyl", 2)]
    with shelf.start():
        assert [shelf.state(title) for title in made] == [[("waiting", 0)]] * 3
        for title in made:
            shelf.sql(GIVE_UP, 7, title["id"])  # fails for good, with this version's tries
    with shelf.start():
        assert [shelf.state(title) for title in made] == [[("failed", 7)]] * 3


def test_a_removed_cover_stays_removed(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start() as (client, app):
        archive(vendors)
        removed = vinyl(client, 1, "Removed")
        drain(app)
        cover = cover_of(client, removed)
        assert client.delete(f"/api/v1/covers/{cover['id']}").status_code == 204
        refused = vinyl(client, 2, "Refused")
        shelf.sql(GIVE_UP, 6, refused["id"])
        shelf.sql(
            "INSERT INTO cover_refusals SELECT ?, 'coverart', id, 'then' FROM users", refused["id"]
        )
    made = len(vendors.calls)
    with shelf.start() as (client, app):
        assert drain(app) == 0
        assert shelf.state(removed) == []
        assert shelf.state(refused) == [("failed", 6)]
    assert len(vendors.calls) == made


def test_not_found_is_left_alone(shelf: Shelf) -> None:
    with shelf.start() as (client, _):
        title = vinyl(client)
        shelf.sql("UPDATE cover_jobs SET state = 'none' WHERE title_id = ?", title["id"])
    with shelf.start():
        assert shelf.state(title) == [("none", 0)]


# --- Polite, and never in the way ---


def test_45_games_take_3_calls_and_45_pictures(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start(()) as (client, _):
        add_games(client, 45)
    shelf.games(45)
    with shelf.start() as (client, app):
        assert drain(app) == 45
    assert [len(numbers) for numbers, _ in shelf.asked] == [20, 20, 5]
    assert len(shelf.pictures) == 45 and len(vendors.calls) == 48
    assert min(gaps([when for _, when in shelf.asked])) >= 5
    assert min(gaps([when for _, when in shelf.pictures])) >= 2


def test_200_games_and_a_record_added_in_the_middle(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start(()) as (client, _):
        add_games(client, 200)
    shelf.games(200)
    with shelf.start() as (client, app):
        assert len(shelf.jobs()) == 200
        for _ in range(50):
            assert step(app)
        archive(vendors)
        record = vinyl(client)
        made = len(vendors.calls)
        assert step(app)
        assert cover_of(client, record) is not None
        assert [call.url.host for call in vendors.calls[made:]][0] == MB
    assert len(shelf.jobs()) == 150


def test_a_busy_service_holds_up_only_its_own(
    shelf: Shelf, clock: FakeClock, vendors: FakeVendors
) -> None:
    with shelf.start() as (client, app):
        vendors.register("GET", BGG, "/xmlapi2/thing", httpx2.Response(503))
        edition(vendors)
        book_picture(vendors)
        archive(vendors)
        made = [book(client), vinyl(client)]
        clock.advance(seconds=1)
        first, second = add_games(client, 2)
        drain(app)
        assert all(cover_of(client, title) is not None for title in made)
        assert [call.url.host for call in vendors.calls].count(BGG) == 1
        assert shelf.state(first) == shelf.state(second) == [("waiting", 0)]
        clock.advance(seconds=30)
        drain(app)
        assert [call.url.host for call in vendors.calls].count(BGG) == 2


def test_an_unreachable_service_rests_for_a_minute(
    shelf: Shelf, clock: FakeClock, vendors: FakeVendors
) -> None:
    with shelf.start() as (client, app):
        vendors.register("GET", BGG, "/xmlapi2/thing", httpx2.Response(502))
        first, second = add_games(client, 2)
        assert drain(app) == 1
        assert shelf.state(second) == shelf.state(first) == [("waiting", 0)]
        clock.advance(seconds=59)
        assert drain(app) == 0
        clock.advance(seconds=1)
        assert drain(app) == 1
        assert shelf.state(second) == shelf.state(first) == [("waiting", 0)]
    asked = [call.url.params["id"].split(",")[0] for call in vendors.calls]
    assert asked == ["2", "1"]  # the second try takes the other title


def test_books_are_a_second_apart(shelf: Shelf, clock: FakeClock, vendors: FakeVendors) -> None:
    when: list[float] = []

    def seen(request: httpx2.Request) -> httpx2.Response:
        when.append(clock.now().timestamp())
        return httpx2.Response(404)

    with shelf.start() as (client, app):
        edition(vendors)
        vendors.register("GET", OL_COVERS, "/b/id/101-L.jpg", seen)
        for number in (1, 1, 1):
            book(client, number)
        assert drain(app) == 3
    assert len(when) == 3 and min(gaps(when)) >= 1
    assert [call.url.host for call in vendors.calls].count(OL) == 1


# --- What Settings says ---


def test_the_counts(shelf: Shelf, vendors: FakeVendors) -> None:
    with shelf.start() as (client, _):
        waiting, none, failed, deleted = add_games(client, 4)
        shelf.sql("UPDATE cover_jobs SET state = 'none' WHERE title_id = ?", none["id"])
        shelf.sql("UPDATE cover_jobs SET state = 'failed' WHERE title_id = ?", failed["id"])
        assert client.delete(f"/api/v1/titles/{deleted['id']}?version=1").status_code == 204
        counted = {"waiting": 1, "not_found": 1, "failed": 1, "unreachable": []}
        assert client.get("/api/v1/covers").json() == counted
        client.cookies.clear()
        assert client.get("/api/v1/covers").status_code == 401
    with shelf.start(()) as (client, _):
        nothing = {"waiting": 0, "not_found": 0, "failed": 0, "unreachable": []}
        assert client.get("/api/v1/covers").json() == nothing
    assert vendors.calls == []
