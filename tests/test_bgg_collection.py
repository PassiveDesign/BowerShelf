"""Reading a BoardGameGeek collection. Every reply here is invented."""

from pathlib import Path

import httpx2
import pytest

from bowershelf.categories.board_game import collection
from bowershelf.categories.contract import Collected, Listing
from bowershelf.db import Database
from bowershelf.lookups.cache import Cache
from bowershelf.lookups.contract import Access, Hidden, NoAccount, Queued, Unreadable
from bowershelf.lookups.http import Web
from bowershelf.migrate import migrate
from tests.conftest import FakeClock, FakeVendors
from tests.vendor_replies import bgg_collection, bgg_entry, bgg_errors

HOST = "boardgamegeek.com"
PATH = "/xmlapi2/collection"


class Net:
    def __init__(self, path: Path, vendors: FakeVendors) -> None:
        migrate(path)
        clock = FakeClock()
        self.vendors = vendors
        web = Web(
            {"BOWERSHELF_BGG_TOKEN": "invented"},
            "",
            clock,
            sleep=lambda seconds: clock.advance(seconds=seconds),
            transport=vendors,
        )
        self.access = Access(web, Cache(Database(path), clock))

    def answer(self, *replies: httpx2.Response) -> None:
        self.vendors.register("GET", HOST, PATH, *replies)

    def ask(self, content: str, status: int = 200, part: str = "base") -> Listing:
        self.answer(httpx2.Response(status, text=content))
        return collection.ask(self.access, "invented", part)

    def both(self, base: str, expansion: str | None = None) -> Collected:
        first = self.ask(base)
        second = self.ask(expansion or bgg_collection(), part="expansion")
        return collection.join({"base": first, "expansion": second})


@pytest.fixture
def net(tmp_path: Path, vendors: FakeVendors) -> Net:
    return Net(tmp_path / "a.db", vendors)


def test_each_part_is_asked_as_documented(net: Net) -> None:
    net.both(bgg_collection(bgg_entry(1)))
    base, expansion = (dict(call.url.params) for call in net.vendors.calls)
    shared = {"username": "invented", "own": "1", "version": "1"}
    assert base == {**shared, "excludesubtype": "boardgameexpansion"}
    assert expansion == {**shared, "subtype": "boardgameexpansion"}
    assert {call.headers["authorization"] for call in net.vendors.calls} == {"Bearer invented"}


def test_the_account_is_one_parameter_whatever_it_holds(net: Net) -> None:
    net.answer(httpx2.Response(200, text=bgg_collection()))
    collection.ask(net.access, "a&own=0 b/\u00fc", "base")
    [call] = net.vendors.calls
    assert call.url.path == PATH
    assert call.url.params.get_list("username") == ["a&own=0 b/\u00fc"]
    assert call.url.params.get_list("own") == ["1"]


def test_only_what_is_owned_comes_in(net: Net) -> None:
    listing = net.ask(
        bgg_collection(
            bgg_entry(1, collid=11),
            bgg_entry(2, collid=12, own="0", marks='wishlist="1" wishlistpriority="1"'),
            bgg_entry(3, collid=13, own="0", marks='prevowned="1" fortrade="1"'),
        )
    )
    assert [row.row_key for row in listing.rows] == ["bgg:1"]
    assert (listing.sent, listing.said, listing.unread) == (3, 3, 0)
    [row] = listing.rows
    assert (row.name, row.detail, row.quantity, row.wants) == ("Tableau 1", "1995", 1, ("1",))
    assert row.cells == {"Name": "Tableau 1", "BGG ID": "1", "Year": "1995"}
    assert row.notes is None and row.copy_details == {} and row.title_details == {}


def test_two_entries_of_one_game_are_two_rows_and_one_entry_twice_is_one(net: Net) -> None:
    found = net.both(
        bgg_collection(bgg_entry(1, collid=11), bgg_entry(1, collid=12), bgg_entry(1, collid=12))
    )
    assert [(row.line, row.row_key) for row in found.rows] == [(1, "bgg:1"), (2, "bgg:1")]


def test_an_expansion_in_both_replies_is_one_expansion(net: Net) -> None:
    found = net.both(
        bgg_collection(bgg_entry(1, collid=11), bgg_entry(2, collid=12)),
        bgg_collection(bgg_entry(2, collid=12, subtype="boardgameexpansion")),
    )
    assert [(row.like_key, row.detail) for row in found.rows] == [
        ("base:1", "1995"),
        ("expansion:2", "1995 \u00b7 Expansion"),
    ]
    assert found.notes == () and found.doubtful == () and found.absent == ()


@pytest.mark.parametrize(
    ("total", "noted", "doubtful"),
    [
        (5, True, ("",)),
        (0, False, ("expansion:",)),
        (None, False, ("expansion:",)),
        ("many", False, ("expansion:",)),
    ],
)
def test_what_it_says_it_holds_is_only_believed_when_more(
    net: Net, total: int | str | None, noted: bool, doubtful: tuple[str, ...]
) -> None:
    found = net.both(bgg_collection(bgg_entry(1), total=total))
    assert len(found.rows) == 1
    assert found.doubtful == doubtful
    expected = "BoardGameGeek said 5 entries and sent 1. What is missing is not listed as gone"
    assert found.notes == ((expected,) if noted else ())


def test_a_kind_that_sent_nothing_says_nothing_about_that_kind(net: Net) -> None:
    found = net.both(bgg_collection(), bgg_collection(bgg_entry(2)))
    assert found.doubtful == ("base:",)
    assert [prefix for prefix, _ in found.absent] == ["base:"]
    assert "listed no base games" in found.absent[0][1]


def test_nothing_owned_is_no_rows(net: Net) -> None:
    assert net.both(bgg_collection()).rows == []


@pytest.mark.parametrize("status", [200, 400, 404])
@pytest.mark.parametrize(
    ("message", "raised"),
    [("Invalid username specified", NoAccount), ("Something else", Hidden)],
)
def test_the_error_shapes(net: Net, status: int, message: str, raised: type[Exception]) -> None:
    with pytest.raises(NoAccount if status == 404 else raised):
        net.ask(bgg_errors(message), status)


@pytest.mark.parametrize(
    "content",
    [
        "<message>Please try again later</message>",
        '<items totalitems="2"><item objectid="1">',
        '<!DOCTYPE items [<!ENTITY a "b">]><items totalitems="0"/>',
        "<items/>",
        "",
    ],
)
def test_a_reply_that_cannot_be_used_is_never_an_empty_one(net: Net, content: str) -> None:
    with pytest.raises(Unreadable):
        net.ask(content)


def test_a_queued_reply_is_told_apart(net: Net) -> None:
    with pytest.raises(Queued):
        net.ask("<message>accepted</message>", 202)


@pytest.mark.parametrize(
    "odd", [bgg_entry(None), bgg_entry("abc"), bgg_entry(0), bgg_entry(2, kind="person")]
)
def test_an_entry_that_cannot_be_understood_puts_everything_in_doubt(net: Net, odd: str) -> None:
    found = net.both(bgg_collection(bgg_entry(1), odd))
    assert found.doubtful == ("",)
    assert found.notes == (
        "BoardGameGeek sent 1 entries that could not be read."
        " What is missing is not listed as gone",
    )


def test_entries_that_all_lack_an_id_are_still_shown(net: Net) -> None:
    found = net.both(bgg_collection(bgg_entry(None, name="A"), bgg_entry(None, name="B")))
    assert [(row.name, row.row_key, row.like_key, row.wants) for row in found.rows] == [
        ("A", "", "", ()),
        ("B", "", "", ()),
    ]
    assert {row.problem for row in found.rows} == {"BoardGameGeek gave no id for this entry"}
    assert found.doubtful == ("",) and len(found.notes) == 1


def test_entries_that_are_all_of_another_kind_are_unreadable(net: Net) -> None:
    with pytest.raises(Unreadable):
        net.both(bgg_collection(bgg_entry(1, kind="person")))


def test_both_notes_when_both_apply(net: Net) -> None:
    found = net.both(bgg_collection(bgg_entry(1), bgg_entry(None), total=9))
    assert len(found.notes) == 2 and found.doubtful == ("",)


def test_markup_in_a_name_stays_plain_text(net: Net) -> None:
    listing = net.ask(bgg_collection(bgg_entry(1, name="&lt;b&gt;Bold&lt;/b&gt; &amp;#039;")))
    assert listing.rows[0].name == "<b>Bold</b> &#039;"


def test_an_edition_is_kept_only_when_it_is_clear(net: Net) -> None:
    found = net.both(
        bgg_collection(
            bgg_entry(1, versions=("Second edition",)),
            bgg_entry(2, versions=("One", "Two")),
            bgg_entry(3, versions=("One",), collid=31),
            bgg_entry(3, versions=("Two",), collid=32),
            bgg_entry(4, versions=("One",), collid=41),
            bgg_entry(4, collid=42),
            bgg_entry(5, versions=("x" * 501,)),
        )
    )
    assert [row.title_details for row in found.rows] == [
        {"edition": "Second edition"},
        {},
        {},
        {},
        {},
        {},
        {},
    ]
    assert found.rows[0].detail == "1995 \u00b7 Second edition"
    assert {row.detail for row in found.rows[1:]} == {"1995"}
