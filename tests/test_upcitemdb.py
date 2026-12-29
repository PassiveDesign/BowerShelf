"""UPCitemdb: shop titles cleaned, the allowance respected and nothing stored."""

from pathlib import Path

import httpx2
import pytest

from bowershelf.categories.board_game import CATEGORY as BOARD_GAME
from bowershelf.categories.video_game import CATEGORY as VIDEO_GAME
from bowershelf.db import Database
from bowershelf.lookups.cache import Cache
from bowershelf.lookups.contract import Access, Busy, ShopFind, UsedUp
from bowershelf.lookups.http import Web
from bowershelf.lookups.upcitemdb import TITLES, UPCITEMDB, clean
from bowershelf.migrate import migrate
from tests.conftest import FakeClock, FakeVendors

HOST = "api.upcitemdb.com"
PATH = "/prod/trial/lookup"
CODE = "4006381333931"


@pytest.mark.parametrize(
    ("listed", "cleaned"),
    [
        ("Buy Ticket to Ride and Get Ticket to Ride London for FREE Board Games", "Ticket to Ride"),
        ("Invented Quest (PlayStation 5)", "Invented Quest"),
        ("Invented Quest [PS4] - Brand New", "Invented Quest"),
        ("Nintendo Switch - Invented Quest - Factory Sealed", "Invented Quest"),
        ("Invented Quest | Xbox One | Free Shipping", "Invented Quest"),
        ("Invented Quest \u2013 Deluxe", "Invented Quest"),
        ("Invented Towers Strategy Game", "Invented Towers"),
        ("Invented Towers Board Game NEW", "Invented Towers"),
        ("Invented Towers Family Game, Sealed", "Invented Towers"),
        ("Invented Quest for Wii U used", "Invented Quest for"),
        ("New Horizons Example", "New Horizons Example"),
        ("  Invented\tQuest   Video Game  ", "Invented Quest"),
        ("\uff29nvented Quest Nintendo DS", "Invented Quest"),
        ("Board Game", "Board Game"),
        ("x" * 300, "x" * 200),
    ],
)
def test_clean(listed: str, cleaned: str) -> None:
    assert clean(listed) == cleaned


class Net:
    def __init__(self, path: Path, vendors: FakeVendors) -> None:
        migrate(path)
        self.clock = FakeClock()
        self.vendors = vendors
        self.database = Database(path)
        web = Web(
            {},
            "",
            self.clock,
            sleep=lambda seconds: self.clock.advance(seconds=seconds),
            transport=vendors,
        )
        self.access = Access(web, Cache(self.database, self.clock))

    def answer(self, *replies: httpx2.Response) -> None:
        self.vendors.register("GET", HOST, PATH, *replies)

    def title(self) -> str:
        return TITLES.find(self.access, CODE).title

    def reset(self, seconds: int) -> dict[str, str]:
        until = int(self.clock.now().timestamp()) + seconds
        return {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": str(until)}


@pytest.fixture
def net(tmp_path: Path, vendors: FakeVendors) -> Net:
    return Net(tmp_path / "a.db", vendors)


def listing(*titles: str, **headers: str) -> httpx2.Response:
    body = {"code": "OK", "items": [{"title": title, "images": ["x"]} for title in titles]}
    return httpx2.Response(200, json=body, headers=headers)


def test_the_first_title_is_read_and_nothing_is_stored(net: Net) -> None:
    net.answer(listing("Invented Quest (PS5)", "Another"))
    assert net.title() == "Invented Quest"
    assert net.title() == "Invented Quest"  # asked again: nothing is cached
    assert len(net.vendors.calls) == 2
    with net.database.read() as connection:
        assert connection.execute("SELECT COUNT(*) FROM lookup_cache").fetchone()[0] == 0


def test_a_code_that_starts_with_0_is_sent_with_12_digits(net: Net) -> None:
    net.answer(listing())
    assert TITLES.find(net.access, "0036000291452").title == ""
    assert net.vendors.calls[0].url.params["upc"] == "036000291452"


@pytest.mark.parametrize(
    "reply",
    [
        httpx2.Response(404, json={"code": "NOT_FOUND"}),
        httpx2.Response(200, json={"code": "OK", "items": []}),
        httpx2.Response(200, json={"items": [{"title": " "}]}),
    ],
)
def test_nothing_known_is_empty(net: Net, reply: httpx2.Response) -> None:
    net.answer(reply)
    assert net.title() == ""


def test_the_last_call_of_the_day_is_the_last(net: Net) -> None:
    net.answer(listing("Invented Quest", **net.reset(3600)), listing("Invented Quest"))
    assert net.title() == "Invented Quest"  # a 200 still says what it says
    with pytest.raises(UsedUp) as used:
        net.title()
    assert str(used.value) == "UPCitemdb is used up for today. You can still search by name"
    assert used.value.seconds == 3600
    assert net.access.web.state(UPCITEMDB) == "busy"
    assert len(net.vendors.calls) == 1
    net.clock.advance(seconds=3600)
    assert net.title() == "Invented Quest"


@pytest.mark.parametrize(("code", "used_up"), [("EXCEED_LIMIT", True), ("TOO_FAST", False)])
def test_a_429_says_which_kind_of_wait(net: Net, code: str, used_up: bool) -> None:
    headers = net.reset(7200) if used_up else {"X-RateLimit-Remaining": "40"}
    net.answer(httpx2.Response(429, json={"code": code}, headers=headers))
    with pytest.raises(Busy) as caught:
        net.title()
    assert isinstance(caught.value, UsedUp) is used_up
    assert caught.value.seconds == (7200 if used_up else 60)
    with pytest.raises(Busy):
        net.title()
    assert len(net.vendors.calls) == 1


@pytest.mark.parametrize(("reset", "seconds"), [("", 3600), ("soon", 3600), ("99999999999", 86400)])
def test_an_odd_reset_is_bounded(net: Net, reset: str, seconds: int) -> None:
    headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": reset}
    net.answer(httpx2.Response(429, headers=headers))
    with pytest.raises(UsedUp) as used:
        net.title()
    assert used.value.seconds == seconds


@pytest.mark.parametrize(
    ("sent", "read"),
    [
        (
            {"category": "  Electronics >  Video Game Consoles "},
            "Electronics > Video Game Consoles",
        ),
        ({}, ""),
        ({"category": 7}, ""),
        ({"category": "x" * 600}, "x" * 500),
    ],
)
def test_the_category_is_read_beside_the_title(
    net: Net, sent: dict[str, object], read: str
) -> None:
    net.answer(httpx2.Response(200, json={"items": [{"title": "Invented Quest", **sent}]}))
    assert TITLES.find(net.access, CODE) == ShopFind("Invented Quest", read)


@pytest.mark.parametrize(
    ("category", "claimed"),
    [
        ("Software > Video Game Software", ["video_game"]),
        ("Electronics > Video Game Consoles", ["video_game"]),
        ("Electronics > Video Game Console Accessories", ["video_game"]),
        ("Toys & Games > Games > Board Games", ["board_game"]),
        ("Toys & Games > Games > Card Games", ["board_game"]),
        ("", []),
        ("Media > Books", []),
        ("Toys & Games", []),
    ],
)
def test_each_kind_of_game_knows_its_shop_categories(category: str, claimed: list[str]) -> None:
    assert [
        one.key
        for one in (VIDEO_GAME, BOARD_GAME)
        for spec in one.lookups
        if spec.shop_claims and spec.shop_claims(category)
    ] == claimed
