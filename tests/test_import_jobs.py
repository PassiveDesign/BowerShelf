"""An account's import at work: waiting, giving up, restarting. Every reply is invented."""

import logging
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import import_jobs
from bowershelf.app import create_app
from bowershelf.categories.registry import MODULES, Registry, load_registry
from bowershelf.config import Settings
from tests.conftest import (
    PASSPHRASE,
    FakeClock,
    FakeVendors,
    cheap_hasher,
    claim,
    make_client,
)
from tests.vendor_replies import bgg_collection, bgg_entry, bgg_errors, bgg_things

HOST = "boardgamegeek.com"
COLLECTION = "/xmlapi2/collection"
THING = "/xmlapi2/thing"
NAME = "zyzzyva marmalade"


def text(content: str, status: int = 200) -> httpx2.Response:
    return httpx2.Response(status, text=content)


QUEUED = text("<message>accepted</message>", 202)


class Bgg:
    """A pretend BoardGameGeek: what it answers, and when it was called."""

    def __init__(self, vendors: FakeVendors, clock: FakeClock) -> None:
        self.vendors = vendors
        self.clock = clock
        self.times: list[float] = []
        self.batches: list[list[int]] = []
        self.parts: list[str] = []
        self.started = clock.now().timestamp()
        self.base: list[httpx2.Response] = []
        self.expansion: list[httpx2.Response] = [text(bgg_collection())]
        self.thing: list[httpx2.Response | None] = [None]  # None: what was asked for
        self.unknown: set[int] = set()
        self.owns(1, 2)
        vendors.register("GET", HOST, COLLECTION, self._collection)
        vendors.register("GET", HOST, THING, self._thing)

    def owns(self, *numbers: int) -> None:
        self.base = [text(bgg_collection(*(bgg_entry(n, collid=n) for n in numbers)))]

    def _next(self, answers: list[Any]) -> Any:
        self.times.append(self.clock.now().timestamp() - self.started)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def _collection(self, request: httpx2.Request) -> httpx2.Response:
        part = "expansion" if "subtype" in request.url.params else "base"
        self.parts.append(part)
        answer: httpx2.Response = self._next(getattr(self, part))
        return httpx2.Response(answer.status_code, content=answer.content)

    def _thing(self, request: httpx2.Request) -> httpx2.Response:
        numbers = [int(n) for n in request.url.params["id"].split(",")]
        self.batches.append(numbers)
        answer = self._next(self.thing)
        if answer is None:
            return text(bgg_things(*(n for n in numbers if n not in self.unknown)))
        return httpx2.Response(answer.status_code, content=answer.content)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={"BOWERSHELF_BGG_TOKEN": "invented"})


def build(
    settings: Settings, clock: FakeClock, vendors: FakeVendors, registry: Registry | None = None
) -> FastAPI:
    return create_app(
        settings,
        registry=registry,
        clock=clock,
        hasher=cheap_hasher(),
        transport=vendors,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        background=False,
    )


@pytest.fixture
def app(settings: Settings, clock: FakeClock, vendors: FakeVendors) -> FastAPI:
    return build(settings, clock, vendors)


@pytest.fixture
def bgg(vendors: FakeVendors, clock: FakeClock) -> Bgg:
    return Bgg(vendors, clock)


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # Open for the whole test: closing it stops the server's way out.
    with make_client(app) as test_client:
        claim(test_client, app)
        yield test_client


@pytest.fixture
def user(app: FastAPI, client: TestClient) -> str:
    with app.state.database.read() as connection:
        return str(connection.execute("SELECT id FROM users").fetchone()[0])


def start(app: FastAPI, user: str, account: str = NAME) -> str:
    category = app.state.registry.get("board_game")
    job = str(uuid4())
    app.state.import_jobs.start(job, user, category, category.accounts[0], account, "shared", None)
    return job


def view(app: FastAPI, user: str) -> dict[str, Any]:
    with app.state.database.read() as connection:
        found = app.state.import_jobs.view(connection, user)
    assert found is not None
    return dict(found)


def drain(app: FastAPI, clock: FakeClock, steps: int = 500) -> None:
    for _ in range(steps):
        wait = app.state.import_jobs.step()
        if wait is None:
            return
        clock.advance(seconds=wait)
    raise AssertionError("The job never ended")


def rows(app: FastAPI, user: str) -> list[tuple[str, bool, str | None]]:
    with app.state.database.read() as connection:
        found = app.state.import_jobs.load(connection, view(app, user)["id"])
    loaded, matches = found
    return [
        (row.name, not isinstance(matches.get(row.line), str) and row.line in matches,
         value if isinstance(value := matches.get(row.line), str) else None)
        for row in loaded
    ]  # fmt: skip


def outcome(app: FastAPI, user: str) -> tuple[str, str, str]:
    job = view(app, user)
    return job["state"], job["code"], job["message"]


def test_202_three_times_then_200(app: FastAPI, clock: FakeClock, bgg: Bgg, user: str) -> None:
    bgg.base = [QUEUED, QUEUED, QUEUED, *bgg.base]
    start(app, user)
    drain(app, clock)
    assert outcome(app, user) == ("ready", "", "")
    assert bgg.parts == ["base"] * 4 + ["expansion"]
    assert bgg.times[:5] == [0, 5, 15, 35, 40]  # the last two: the service's own pause
    assert len(bgg.batches) == 1


def test_202_for_ever_ends_after_ten_minutes(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    bgg.base = [QUEUED]
    start(app, user)
    drain(app, clock)
    assert outcome(app, user) == (
        "failed",
        "waited_too_long",
        "BoardGameGeek did not have this collection ready within 10 minutes."
        " Nothing here was changed. Try again later",
    )
    assert 600 <= bgg.times[-1] <= 640
    assert len(bgg.parts) == 23 and bgg.batches == []


def test_503_half_way_is_waited_out(app: FastAPI, clock: FakeClock, bgg: Bgg, user: str) -> None:
    bgg.owns(*range(1, 46))
    bgg.thing = [None, httpx2.Response(503), None]
    start(app, user)
    for _ in range(4):  # two parts, a batch, the busy one
        clock.advance(seconds=app.state.import_jobs.step())
    job = view(app, user)
    assert (job["state"], job["done"], job["total"], job["pause"]) == ("details", 20, 45, 30)
    drain(app, clock)
    assert outcome(app, user) == ("ready", "", "")
    assert [len(batch) for batch in bgg.batches] == [20, 20, 20, 5]
    assert bgg.batches[1] == bgg.batches[2]  # only the refused one is asked again
    assert all(found for _, found, _ in rows(app, user))


def test_45_games_are_two_collection_calls_and_three_batches(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    bgg.owns(*range(1, 46))
    start(app, user)
    drain(app, clock)
    assert bgg.parts == ["base", "expansion"]
    assert [len(batch) for batch in bgg.batches] == [20, 20, 5]
    job = view(app, user)
    assert (job["state"], job["done"], job["total"]) == ("ready", 45, 45)


def test_503_for_ever_leaves_reasons_and_again_picks_them_up(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    bgg.thing = [httpx2.Response(503)]
    job = start(app, user)
    drain(app, clock)
    reason = "BoardGameGeek is too busy. Try again later"
    assert outcome(app, user) == ("ready", "", "")
    assert [row[1:] for row in rows(app, user)] == [(False, reason)] * 2
    assert len(bgg.batches) == 4
    bgg.thing = [None]
    clock.advance(seconds=900)
    app.state.import_jobs.again(job, user)
    drain(app, clock)
    assert all(found for _, found, _ in rows(app, user)) and len(bgg.batches) == 5


def test_503_for_ever_while_asking(app: FastAPI, clock: FakeClock, bgg: Bgg, user: str) -> None:
    bgg.base = [httpx2.Response(503)]
    start(app, user)
    drain(app, clock)
    assert outcome(app, user)[:2] == ("failed", "busy")
    assert len(bgg.parts) == 4


def test_a_game_with_no_details(app: FastAPI, clock: FakeClock, bgg: Bgg, user: str) -> None:
    bgg.unknown = {2}
    start(app, user)
    drain(app, clock)
    assert [row[1:] for row in rows(app, user)] == [
        (True, None),
        (False, "BoardGameGeek has no details for this game"),
    ]
    assert view(app, user)["done"] == 2


@pytest.mark.parametrize(
    ("answer", "code", "calls"),
    [
        (text('<items totalitems="1"><item'), "unreadable", 3),
        (httpx2.Response(418), "failed", 3),
        (httpx2.Response(401), "refused", 1),
        (text(bgg_collection()), "empty", 2),
        (text(bgg_errors("Invalid username specified")), "unknown_account", 1),
        (text(bgg_errors("Not for you"), 400), "hidden", 1),
    ],
    ids=["cut off", "failed", "refused", "empty", "unknown", "hidden"],
)
def test_what_ends_the_wait_for_the_collection(
    app: FastAPI,
    clock: FakeClock,
    bgg: Bgg,
    user: str,
    answer: httpx2.Response,
    code: str,
    calls: int,
) -> None:
    bgg.base = [answer]
    start(app, user)
    drain(app, clock)
    job = view(app, user)
    assert (job["state"], job["code"], job["total"]) == ("failed", code, 0)
    assert job["message"].startswith("BoardGameGeek")
    assert len(bgg.parts) == calls and bgg.batches == []


def test_replies_that_say_more_than_they_send_and_send_nothing(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    bgg.base = [text(bgg_collection(total=3))]
    start(app, user)
    drain(app, clock)
    assert outcome(app, user)[:2] == ("failed", "unreadable")
    assert len(bgg.parts) == 2


def test_a_cut_off_details_reply_loses_only_its_batch(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    bgg.owns(*range(1, 46))
    broken = text("<items><item")
    bgg.thing = [broken, broken, None]
    start(app, user)
    drain(app, clock)
    reasons = [row[2] for row in rows(app, user)]
    cut = "BoardGameGeek's reply was cut short or cannot be read"
    assert reasons == [cut] * 20 + [None] * 25
    assert [len(batch) for batch in bgg.batches] == [20, 20, 20, 5]
    assert bgg.times[3] - bgg.times[2] >= 10


def test_three_lost_batches_in_a_row_end_the_details(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    bgg.owns(*range(1, 101))
    bgg.thing = [httpx2.Response(418)]
    start(app, user)
    drain(app, clock)
    assert outcome(app, user)[0] == "ready"
    assert len(bgg.batches) == 6
    assert {row[2] for row in rows(app, user)} == {"BoardGameGeek could not be reached"}


def test_a_refused_key_in_the_details(app: FastAPI, clock: FakeClock, bgg: Bgg, user: str) -> None:
    bgg.owns(*range(1, 46))
    bgg.thing = [httpx2.Response(401)]
    start(app, user)
    drain(app, clock)
    assert outcome(app, user)[0] == "ready"
    assert {row[2] for row in rows(app, user)} == {"BoardGameGeek refused this server's key"}
    assert len(bgg.batches) == 1


def test_more_entries_than_can_be_brought_in(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert import_jobs.MOST_ROWS == 2000
    bgg.owns(*range(1, 2002))
    start(app, user)
    drain(app, clock)
    assert outcome(app, user) == (
        "failed",
        "too_many",
        "That collection has more than 2000 entries, more than can be brought in",
    )
    assert bgg.batches == []


def test_a_restart_while_waiting_for_the_collection(
    app: FastAPI,
    settings: Settings,
    clock: FakeClock,
    vendors: FakeVendors,
    bgg: Bgg,
    user: str,
) -> None:
    bgg.base = [QUEUED]
    start(app, user)
    app.state.import_jobs.step()
    again = build(settings, clock, vendors)
    assert outcome(again, user) == (
        "failed",
        "interrupted",
        "BowerShelf restarted before the collection had arrived. Start again",
    )
    assert again.state.import_jobs.step() is None and len(bgg.parts) == 1


def test_a_restart_while_fetching_details_goes_on(
    app: FastAPI,
    settings: Settings,
    clock: FakeClock,
    vendors: FakeVendors,
    bgg: Bgg,
    user: str,
) -> None:
    bgg.owns(*range(1, 46))
    start(app, user)
    for _ in range(3):
        clock.advance(seconds=app.state.import_jobs.step())
    again = build(settings, clock, vendors)
    drain(again, clock)
    assert outcome(again, user)[0] == "ready"
    assert [len(batch) for batch in bgg.batches] == [20, 20, 5]
    assert len(bgg.parts) == 2  # the rows are stored, and need no name


def test_a_job_whose_importer_is_gone_is_deleted(
    app: FastAPI,
    settings: Settings,
    clock: FakeClock,
    vendors: FakeVendors,
    bgg: Bgg,
    user: str,
) -> None:
    start(app, user)
    registry = load_registry(MODULES)
    without = Registry([replace(category, accounts=()) for category in registry])
    build(settings, clock, vendors, without)
    with app.state.database.read() as connection:
        assert connection.execute("SELECT COUNT(*) FROM import_jobs").fetchone()[0] == 0


@pytest.mark.parametrize("phase", ["collection", "thing"])
def test_closing_during_a_call_writes_nothing(
    app: FastAPI, clock: FakeClock, vendors: FakeVendors, bgg: Bgg, user: str, phase: str
) -> None:
    start(app, user)
    if phase == "thing":
        app.state.import_jobs.step()
        clock.advance(seconds=1)
        app.state.import_jobs.step()

    def closing(request: httpx2.Request) -> httpx2.Response:
        app.state.lookups.web.close()
        return text(bgg_things(1, 2) if phase == "thing" else bgg_collection())

    vendors.register("GET", HOST, f"/xmlapi2/{phase}", closing)
    before = view(app, user)
    clock.advance(seconds=10)
    app.state.import_jobs.step()
    assert view(app, user) == before


@pytest.mark.parametrize("phase", ["collection", "thing"])
def test_a_job_dropped_during_a_call_is_not_written(
    app: FastAPI, clock: FakeClock, vendors: FakeVendors, bgg: Bgg, user: str, phase: str
) -> None:
    job = start(app, user)
    if phase == "thing":
        app.state.import_jobs.step()
        clock.advance(seconds=1)
        app.state.import_jobs.step()

    def dropping(request: httpx2.Request) -> httpx2.Response:
        app.state.import_jobs.drop(job, user)
        return text(bgg_things(1, 2) if phase == "thing" else bgg_collection(bgg_entry(1)))

    vendors.register("GET", HOST, f"/xmlapi2/{phase}", dropping)
    drain(app, clock)
    with app.state.database.read() as connection:
        for table in ("import_jobs", "import_job_rows"):
            assert connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0  # noqa: S608


def test_two_peoples_jobs_take_turns(
    app: FastAPI, client: TestClient, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    body = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    made = client.post("/api/v1/users", json=body)
    assert made.status_code == 201, made.text
    with app.state.database.read() as connection:
        second = connection.execute("SELECT id FROM users WHERE username = 'second'").fetchone()[0]
    start(app, user, "one")
    start(app, second, "two")
    called = []
    for _ in range(4):
        clock.advance(seconds=app.state.import_jobs.step() or 5)
        called.append(bgg.vendors.calls[-1].url.params.get("username"))
    assert called == ["one", "two", "one", "two"]


def test_finished_jobs_are_tidied_after_a_day(
    app: FastAPI, clock: FakeClock, bgg: Bgg, user: str
) -> None:
    start(app, user)
    drain(app, clock)
    clock.advance(hours=23)
    app.state.import_jobs.step()
    assert view(app, user)["state"] == "ready"
    clock.advance(hours=1, seconds=61)
    app.state.import_jobs.step()
    with app.state.database.read() as connection:
        assert app.state.import_jobs.view(connection, user) is None


def inside(folder: Path, words: bytes) -> list[str]:
    return [
        path.name for path in folder.rglob("*") if path.is_file() and words in path.read_bytes()
    ]


@pytest.mark.parametrize("ending", ["whole", "failing", "raising"])
def test_the_username_is_written_nowhere(
    app: FastAPI,
    settings: Settings,
    clock: FakeClock,
    bgg: Bgg,
    user: str,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    ending: str,
) -> None:
    # The levels the server sets when it is run.
    caplog.set_level(logging.INFO)
    for name in ("httpx2", "httpcore2"):
        caplog.set_level(logging.WARNING, logger=name)
    if ending == "failing":
        bgg.base = [httpx2.Response(418)]
    job = start(app, user)
    if ending == "raising":

        def raising(request: httpx2.Request) -> httpx2.Response:
            raise RuntimeError(f"broke on {request.url}")

        bgg.vendors.register("GET", HOST, COLLECTION, raising)
    drain(app, clock)
    assert view(app, user)["state"] == ("ready" if ending == "whole" else "failed")
    assert job
    words = ["zyzzyva", "marmalade"]
    for word in words:
        assert inside(settings.config_dir, word.encode()) == []
        assert not [record for record in caplog.records if word in repr(vars(record))]
    if ending == "raising":
        assert "An import stopped: RuntimeError" in caplog.text
