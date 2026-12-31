"""A service that is away: nothing is lost, and nothing is pressed."""

import threading
import time
from collections.abc import Callable, Iterator
from datetime import timedelta
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.api.catalogue import NewTitle, write_title
from bowershelf.config import Settings
from bowershelf.lookups.coverart import COVER_ART, MUSICBRAINZ
from bowershelf.lookups.scryfall import SCRYFALL as SCRYFALL_VENDOR
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import Account, FakeClock, FakeVendors, claim, make_client
from tests.records import record_body
from tests.test_covers import (
    CAA,
    MB,
    PICTURES,
    SCRYFALL,
    answer,
    card,
    cover_of,
    front,
    jobs,
    jpeg,
    step,
    vinyl,
)
from tests.test_saved_covers import (
    BGG,
    BOTH,
    GEEKDO,
    KEY,
    OL,
    book,
    described,
    game,
    make_app,
    thing,
)
from tests.vendor_replies import card_id, discogs_release, linked_releases, scryfall_card

PICTURE = jpeg()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    keys = {KEY: "invented-token", "BOWERSHELF_DISCOGS_TOKEN": "invented-key"}
    return Settings(config_dir=tmp_path, lookup_keys=keys, store_covers=BOTH)


def refused_connection(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectError("unreachable", request=request)


def too_long(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ConnectTimeout("too long", request=request)


def status(code: int) -> Callable[[httpx2.Request], httpx2.Response]:
    return lambda request: httpx2.Response(code)


def trickled(clock: FakeClock) -> Callable[[httpx2.Request], httpx2.Response]:
    def slowly() -> Iterator[bytes]:
        for _ in range(5):
            clock.advance(seconds=8)
            yield b"x" * 70_000

    return lambda request: httpx2.Response(200, content=slowly())


def drain(app: FastAPI) -> int:
    done = 0
    while step(app):
        done += 1
    return done


def minute(app: FastAPI, clock: FakeClock, times: int = 1) -> None:
    """The worker does what is due, and a minute passes."""
    for _ in range(times):
        drain(app)
        clock.advance(minutes=1)


def away(client: TestClient) -> list[str]:
    return [item["label"] for item in client.get("/api/v1/covers").json()["unreachable"]]


class Releases:
    """MusicBrainz links each record to a release of its own, or is not there."""

    def __init__(self, vendors: FakeVendors, clock: FakeClock, count: int) -> None:
        self.clock = clock
        self.down: Callable[[httpx2.Request], httpx2.Response] | None = None
        self.asked: list[float] = []
        self.pictured: list[float] = []
        self.bad: set[int] = set()  # releases whose picture always gives 500
        self.tries: dict[int, list[float]] = {}
        vendors.register("GET", MB, "/ws/2/url", self._linked)
        for number in range(1, count + 1):
            vendors.register("GET", CAA, front(number), self._picture(number))

    def _now(self) -> float:
        return self.clock.now().timestamp()

    def _linked(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(self._now())
        if self.down is not None:
            return self.down(request)
        number = int(request.url.params["resource"].rsplit("/", 1)[1])
        return httpx2.Response(200, json=linked_releases(number))

    def _picture(self, number: int) -> Callable[[httpx2.Request], httpx2.Response]:
        def shown(request: httpx2.Request) -> httpx2.Response:
            self.pictured.append(self._now())
            self.tries.setdefault(number, []).append(self._now())
            return httpx2.Response(500) if number in self.bad else answer(PICTURE)

        return shown


def records(client: TestClient, clock: FakeClock, count: int) -> list[dict[str, Any]]:
    """Each a second newer than the one before."""
    made = []
    for number in range(1, count + 1):
        made.append(vinyl(client, number, f"Album {number}"))
        clock.advance(seconds=1)
    return made


def gaps(times: list[float]) -> list[float]:
    return [later - earlier for earlier, later in zip(times, times[1:], strict=False)]


def test_three_days_away_and_back(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
    capsys: pytest.CaptureFixture[str],
) -> None:
    service = Releases(vendors, clock, 40)
    service.down = too_long
    made = records(client, clock, 40)
    back = clock.now() + timedelta(days=3)
    while clock.now() < back:
        minute(app, clock)
    assert jobs(settings) == [("waiting", 0)] * 40
    calls = len(vendors.calls)
    assert calls == 16 and max(gaps(service.asked)) <= 6 * 3600 + 60

    service.down = None
    waited = 0
    while not step(app):
        clock.advance(minutes=1)
        waited += 1
        assert waited <= 6 * 60
    drain(app)  # one unbroken run brings the rest
    assert jobs(settings) == []
    covered = sum(cover_of(client, title) is not None for title in made)
    assert covered == 40
    slack = 0.001  # the clock counts in floating point
    assert min(gaps(service.asked[calls:])) >= MUSICBRAINZ.hosts[MB] - slack
    assert min(gaps(service.pictured)) >= COVER_ART.hosts[CAA] - slack
    with capsys.disabled():
        print(f"\nOUTAGE 3 days, 40 titles, calls {calls}, covers {covered}")


KINDS = {
    "connection": refused_connection,
    "timeout": too_long,
    "500": status(500),
    "502": status(502),
    "504": status(504),
}


@pytest.mark.parametrize("kind", [*KINDS, "slow"])
@pytest.mark.parametrize("where", ["musicbrainz", "archive", "openlibrary", "scryfall", "bgg"])
def test_each_kind_of_outage_uses_no_try(
    where: str,
    kind: str,
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    broken = trickled(clock) if kind == "slow" else KINDS[kind]
    if where == "musicbrainz":
        vendors.register("GET", MB, "/ws/2/url", broken)
        vinyl(client)
    elif where == "archive":
        vendors.json(MB, "/ws/2/url", linked_releases(1))
        vendors.register("GET", CAA, front(1), broken)
        vinyl(client)
    elif where == "openlibrary":
        vendors.register("GET", OL, "/api/books", broken)
        book(client)
    elif where == "scryfall":
        vendors.register("GET", SCRYFALL, f"/cards/{card_id(2)}", broken)
        card(client, 2)
    else:
        described(vendors, thing())
        vendors.register("GET", GEEKDO, "/original.jpg", broken)
        game(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 0)]
    assert not step(app)


def test_an_error_document_uses_no_try(
    client: TestClient, account: Account, app: FastAPI, settings: Settings, vendors: FakeVendors
) -> None:
    described(vendors, "<errors><error><message>Something broke</message></error></errors>")
    game(client)
    assert step(app)
    assert jobs(settings) == [("waiting", 0)]
    assert away(client) == ["BoardGameGeek"]


@pytest.mark.parametrize("bad", [{4}, {3, 4}], ids=["one", "two"])
def test_bad_titles_do_not_stop_the_others(
    bad: set[int],
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    vendors: FakeVendors,
) -> None:
    service = Releases(vendors, clock, 4)
    service.bad = bad
    for number in (1, 2, 3, 4):
        vendors.json("api.discogs.com", f"/releases/{number}", discogs_release(number))
    made = records(client, clock, 4)
    minute(app, clock, 30)
    assert [cover_of(client, title) is not None for title in made] == [
        number not in bad for number in (1, 2, 3, 4)
    ]
    minute(app, clock, 3 * 24 * 60)
    # Each grows rarer. The service is asked at least every six hours, by one title or another.
    for number in bad:
        between = gaps(service.tries[number])
        assert between[-1] > between[0]
    together = sorted(when for number in bad for when in service.tries[number])
    assert max(gaps(together)) <= 6 * 3600 + 120


def until_tried(app: FastAPI, clock: FakeClock, service: Releases, number: int) -> None:
    before = len(service.tries[number])
    while len(service.tries[number]) == before:
        minute(app, clock)


def minutes_until_covered(
    client: TestClient, app: FastAPI, clock: FakeClock, title: dict[str, Any]
) -> int:
    waited = 0
    drain(app)
    while cover_of(client, title) is None:
        assert waited < 24 * 60
        minute(app, clock)
        drain(app)
        waited += 1
    return waited


def test_one_broken_picture_does_not_delay_later_covers(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    vendors: FakeVendors,
) -> None:
    """Alone in the queue, so that nothing else is answered between its failures."""
    service = Releases(vendors, clock, 3)
    service.bad = {1}
    vendors.json("api.discogs.com", "/releases/1", discogs_release(1))
    vinyl(client, 1, "Broken")
    minute(app, clock, 2 * 24 * 60)
    for number in (2, 3):
        until_tried(app, clock, service, 1)
        added = vinyl(client, number, f"Ordinary {number}")
        assert minutes_until_covered(client, app, clock, added) <= 1
        assert away(client) == []
    until_tried(app, clock, service, 1)
    assert away(client) == []  # the others are answered: the fault is that title's


def test_a_second_service_that_is_away_holds_up_only_its_own(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    """Every fourth record is known at Discogs only, and Discogs does not answer."""
    service = Releases(vendors, clock, 200)
    only_discogs = set(range(4, 201, 4))

    def linked(request: httpx2.Request) -> httpx2.Response:
        number = int(request.url.params["resource"].rsplit("/", 1)[1])
        numbers = () if number in only_discogs else (number,)
        return httpx2.Response(200, json=linked_releases(*numbers))

    vendors.register("GET", MB, "/ws/2/url", linked)
    for number in only_discogs:
        vendors.register("GET", "api.discogs.com", f"/releases/{number}", too_long)
    made = records(client, clock, 200)
    drain(app)  # one unbroken run: no minute is waited for any of them
    others = [title for n, title in enumerate(made, 1) if n not in only_discogs]
    assert sum(cover_of(client, title) is not None for title in others) == 150
    assert jobs(settings) == [("waiting", 0)] * 50
    assert away(client) == ["Discogs"]
    service.bad = set()
    asked = len([call for call in vendors.calls if call.url.host == "api.discogs.com"])
    minute(app, clock, 24 * 60)
    probes = len([call for call in vendors.calls if call.url.host == "api.discogs.com"]) - asked
    assert 4 <= probes <= 9  # one title at a time, on the ladder
    vendors.register("GET", MB, "/ws/2/url", service._linked)
    later = vinyl(client, 201, "Added while it is away")
    vendors.register("GET", CAA, front(201), answer(PICTURE))
    assert minutes_until_covered(client, app, clock, later) == 0


def test_busy_does_not_end_an_outage(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    vendors.register("GET", MB, "/ws/2/url", refused_connection, status(503))
    vinyl(client)
    assert step(app)
    clock.advance(minutes=1)
    assert step(app)
    assert jobs(settings) == [("waiting", 0)]
    assert away(client) == ["MusicBrainz"]


def scryfall_ready(vendors: FakeVendors, number: int = 2) -> None:
    vendors.json(SCRYFALL, f"/cards/{card_id(number)}", scryfall_card(number))
    vendors.register("GET", PICTURES, f"/normal/front/{number}.jpg", answer(PICTURE))


def test_another_type_goes_on(
    client: TestClient, account: Account, app: FastAPI, clock: FakeClock, vendors: FakeVendors
) -> None:
    vendors.register("GET", MB, "/ws/2/url", refused_connection)
    scryfall_ready(vendors)
    made = card(client, 2)
    clock.advance(seconds=1)
    vinyl(client)
    assert drain(app) == 2
    assert cover_of(client, made) is not None


def test_the_service_answering_somebody_ends_the_wait(
    client: TestClient, account: Account, app: FastAPI, clock: FakeClock, vendors: FakeVendors
) -> None:
    vendors.register("GET", SCRYFALL, f"/cards/{card_id(2)}", refused_connection)
    title = card(client, 2)
    for _ in range(3):
        assert step(app)
        clock.advance(minutes=30)
    assert step(app)  # the fourth: now two hours to wait
    clock.advance(minutes=1)
    assert not step(app)
    scryfall_ready(vendors)
    app.state.lookups.web.get_json(SCRYFALL_VENDOR, f"https://{SCRYFALL}/cards/{card_id(2)}")
    assert step(app)
    assert cover_of(client, title) is not None


def test_asking_for_a_cover_tries_now(
    client: TestClient, account: Account, app: FastAPI, clock: FakeClock, vendors: FakeVendors
) -> None:
    vendors.register("GET", SCRYFALL, f"/cards/{card_id(2)}", refused_connection)
    title = card(client, 2)
    for _ in range(4):
        assert step(app)
        clock.advance(minutes=30)
    assert not step(app)
    scryfall_ready(vendors)
    assert client.post(f"/api/v1/titles/{title['id']}/cover").status_code == 202
    assert step(app)
    assert cover_of(client, title) is not None


def test_a_restart_in_an_outage_loses_nothing(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors
) -> None:
    settings = Settings(config_dir=tmp_path)
    vendors.register("GET", MB, "/ws/2/url", refused_connection)
    first = make_app(settings, clock, vendors)
    with make_client(first) as client:
        claim(client, first)
        vinyl(client)
        assert step(first)
    again = make_app(settings, clock, vendors)
    assert step(again) and not step(again)  # one more probe, at once
    assert jobs(settings) == [("waiting", 0)]
    assert len(vendors.calls) == 2


def test_settings_names_the_service_while_it_is_away(
    client: TestClient, account: Account, app: FastAPI, clock: FakeClock, vendors: FakeVendors
) -> None:
    vendors.register("GET", MB, "/ws/2/url", refused_connection)
    title = vinyl(client)
    assert away(client) == []
    assert step(app)
    assert client.get("/api/v1/covers").json()["unreachable"] == [
        {"key": "musicbrainz", "label": "MusicBrainz"}
    ]
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    assert away(client) == []  # nothing waits for it
    vinyl(client, 2, "Another")
    Releases(vendors, clock, 2)
    minute(app, clock, 10)
    assert away(client) == []


def test_a_picture_at_bgg_is_the_same_service(
    client: TestClient, account: Account, app: FastAPI, vendors: FakeVendors
) -> None:
    described(vendors, thing())
    vendors.register("GET", GEEKDO, "/original.jpg", status(502))
    game(client)
    assert step(app)
    assert away(client) == ["BoardGameGeek"]
    assert BGG in [call.url.host for call in vendors.calls]


@pytest.mark.parametrize(
    ("count", "bad"),
    [
        (28, set(range(21, 29))),
        (40, set(range(21, 41))),
        (60, set(range(1, 11)) | set(range(41, 61))),
    ],
    ids=["8-newest", "20-newest", "both-ends"],
)
def test_a_run_of_broken_pictures_does_not_starve_the_others(
    count: int,
    bad: set[int],
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
) -> None:
    """More of them than one day has probes, and they are asked first."""
    service = Releases(vendors, clock, count)
    service.bad = bad
    for number in bad:
        vendors.json("api.discogs.com", f"/releases/{number}", discogs_release(number))
    made = records(client, clock, count)
    good = [title for n, title in enumerate(made, 1) if n not in bad]
    minute(app, clock, 2 * 60)
    assert sum(cover_of(client, title) is not None for title in good) == len(good)
    # The broken ones go on being tried, ever more rarely, and use up nothing.
    minute(app, clock, 4 * 24 * 60)
    assert jobs(settings) == [("waiting", 0)] * len(bad)
    together = sorted(when for number in bad for when in service.tries[number])
    assert max(gaps(together)) <= 6 * 3600 + 120
    late = [when for when in together if when > together[-1] - 24 * 3600]
    assert len(late) <= 4 * len(bad) + 1  # each is left alone for six hours
    added = vinyl(client, count + 1, "Added later")
    vendors.register("GET", CAA, front(count + 1), answer(PICTURE))
    assert minutes_until_covered(client, app, clock, added) <= 1
    assert away(client) == []


def many_waiting(app: FastAPI, account: Account, clock: FakeClock, count: int) -> None:
    """Records written straight into the database, each with its cover to fetch."""
    user = SignedInUser(account.user_id, "first", "First", True, 1, "")
    registry = app.state.registry
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), registry)
        for number in range(1, count + 1):
            body = record_body(f"Invented Album {number:04}", details={"discogs_id": number})
            write_title(writer, registry, NewTitle.model_validate(body), "AUD")


def test_3000_waiting_covers_and_a_service_down(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    settings: Settings,
    vendors: FakeVendors,
    capsys: pytest.CaptureFixture[str],
) -> None:
    vendors.register("GET", MB, "/ws/2/url", too_long)
    many_waiting(app, account, clock, 3000)
    assert jobs(settings) == [("waiting", 0)] * 3000
    started = time.perf_counter()
    drain(app)
    taken = time.perf_counter() - started
    with capsys.disabled():
        print(f"\nTIME first run of 3,000 waiting covers {taken * 1000:.0f}")
    assert taken < 10
    assert len(vendors.calls) == 1
    assert jobs(settings) == [("waiting", 0)] * 3000


def test_pages_answer_during_the_first_run(
    client: TestClient,
    account: Account,
    app: FastAPI,
    clock: FakeClock,
    vendors: FakeVendors,
) -> None:
    vendors.register("GET", MB, "/ws/2/url", too_long)
    many_waiting(app, account, clock, 3000)
    worker = threading.Thread(target=drain, args=(app,))
    worker.start()
    taken: list[float] = []
    while worker.is_alive() or not taken:
        started = time.perf_counter()
        assert client.get("/api/v1/home").status_code == 200
        taken.append(time.perf_counter() - started)
    worker.join()
    assert max(taken) < 1
