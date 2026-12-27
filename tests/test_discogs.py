"""Discogs, against invented replies in the documented shapes."""

import json
from pathlib import Path

import httpx2
import pytest

from bowershelf.categories.vinyl import CATEGORY, TitleDetails
from bowershelf.db import Database
from bowershelf.lookups.cache import Cache
from bowershelf.lookups.contract import Access, BadQuery, Failed, NotConfigured
from bowershelf.lookups.discogs import DISCOGS, Discogs, release_id
from bowershelf.lookups.http import Web
from bowershelf.migrate import migrate
from tests.conftest import FakeClock, FakeVendors
from tests.vendor_replies import (
    BARCODE,
    PRIMARY,
    THUMB,
    UPC,
    discogs_release,
    discogs_result,
    discogs_search,
)

API = "api.discogs.com"
KEY = "BOWERSHELF_DISCOGS_TOKEN"


@pytest.fixture
def database(tmp_path: Path) -> Database:
    migrate(tmp_path / "a.db")
    return Database(tmp_path / "a.db")


@pytest.fixture
def access(database: Database, vendors: FakeVendors) -> Access:
    clock = FakeClock()
    web = Web(
        {KEY: "invented-key"},
        "",
        clock,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        transport=vendors,
    )
    return Access(web, Cache(database, clock))


@pytest.fixture
def discogs() -> Discogs:
    provider = CATEGORY.lookups[0].provider
    assert isinstance(provider, Discogs)
    return provider


def params(request: httpx2.Request) -> dict[str, str]:
    return dict(request.url.params)


def test_a_barcode_search(access: Access, discogs: Discogs, vendors: FakeVendors) -> None:
    second = discogs_result(
        2,
        year=None,
        country=None,
        format=None,
        label=None,
        catno=None,
        thumb="https://example.test/thumb.jpeg",
        title=None,
    )
    vendors.json(API, "/database/search", discogs_search(discogs_result(), second, pages=2))
    results = discogs.search(access, "barcode", f" {BARCODE[:1]} {BARCODE[1:]} ")
    first, other = results.candidates
    assert results.more
    assert (first.ref, first.name, first.link) == (
        "1",
        "Artist One - Album One",
        "https://www.discogs.com/release/1",
    )
    assert first.detail == "1987 \u00b7 Nowhere \u00b7 Vinyl, LP \u00b7 Label One \u00b7 CAT 1"
    assert first.image == THUMB
    assert (other.name, other.detail, other.image) == ("Release 2", "Year not given", None)
    [call] = vendors.calls
    assert params(call) == {"barcode": BARCODE, "type": "release", "per_page": "50"}
    assert call.headers["authorization"] == "Discogs token=invented-key"
    assert call.headers["accept"] == "application/vnd.discogs.v2.plaintext+json"
    assert discogs.search(access, "barcode", BARCODE) == results  # from the cache
    assert len(vendors.calls) == 1


def test_a_code_with_a_leading_zero_is_asked_both_ways(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    def answer(request: httpx2.Request) -> httpx2.Response:
        found = [discogs_result()] if len(request.url.params["barcode"]) == 13 else []
        return httpx2.Response(200, json=discogs_search(*found))

    vendors.register("GET", API, "/database/search", answer)
    assert len(discogs.search(access, "barcode", UPC).candidates) == 1
    assert [params(call)["barcode"] for call in vendors.calls] == [UPC, f"0{UPC}"]


def test_the_thirteen_digit_form_is_not_asked_when_twelve_found_something(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    vendors.json(API, "/database/search", discogs_search(discogs_result()))
    discogs.search(access, "barcode", f"0{UPC}")
    assert [params(call)["barcode"] for call in vendors.calls] == [UPC]


def test_a_text_search(access: Access, discogs: Discogs, vendors: FakeVendors) -> None:
    vendors.json(API, "/database/search", discogs_search())
    assert discogs.search(access, "text", "artist one album").candidates == []
    [call] = vendors.calls
    assert params(call) == {
        "q": "artist one album",
        "format": "Vinyl",
        "type": "release",
        "per_page": "50",
    }


@pytest.mark.parametrize(
    "text",
    [
        "249504",
        "r249504",
        "[r249504]",
        " https://www.discogs.com/release/249504 ",
        "https://www.discogs.com/release/249504-Artist-One-Album-One",
        "https://www.discogs.com/Artist-One-Album-One/release/249504",
        "https://discogs.com/de/release/249504?ev=1",
        "https://m.discogs.com/release/249504#images",
        "www.discogs.com/release/249504/",
        "discogs.com/release/249504",
    ],
)
def test_release_addresses(text: str) -> None:
    assert release_id(text) == 249504


@pytest.mark.parametrize(
    "text",
    [
        "",
        "0",
        "12345678901",
        "https://www.discogs.com/artist/1-Artist-One",
        "https://www.discogs.com/release/12abc",
        "https://www.discogs.com/?next=/release/1",
        "https://example.test/release/1",
        "https://discogs.com.example.test/release/1",
        "ftp://discogs.com/release/1",
        "r1 and more",
    ],
)
def test_other_addresses_are_refused(text: str) -> None:
    with pytest.raises(BadQuery):
        release_id(text)


def test_a_master_address_says_so() -> None:
    with pytest.raises(BadQuery, match="master page"):
        release_id("https://www.discogs.com/master/96559-Artist-One")


def test_a_pasted_address_is_one_candidate_and_is_never_requested(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    vendors.json(API, "/releases/7", discogs_release(7))
    [found] = discogs.search(
        access, "release_url", "https://www.discogs.com/Artist-One/release/7"
    ).candidates
    assert (found.ref, found.name, found.image) == ("7", "Artist One (2) - Album One", PRIMARY)
    assert vendors.urls() == [f"https://{API}/releases/7"]


def test_the_mapping(access: Access, discogs: Discogs, vendors: FakeVendors) -> None:
    vendors.json(API, "/releases/1", discogs_release())
    found = discogs.fetch(access, "1", fresh=False)
    assert (found.ref, found.name, found.year, found.barcodes, found.image) == (
        "1",
        "Album One",
        1987,
        [BARCODE],
        PRIMARY,
    )
    assert found.details == {
        "artists": ["Artist One"],
        "label": "Label One",
        "catalogue_number": "CAT 1",
        "country": "Nowhere",
        "release_date": "1987-05",
        "format_text": '2 \u00d7 Vinyl, LP, Album, 12", 33 \u2153 RPM',
        "discs": 2,
        "size": '12"',
        "speed": "33 \u2153 RPM",
        "colour": "Red",
        "genres": ["Genre One"],
        "styles": ["Style One"],
        "track_list": [
            {"position": "A1", "title": "Track One", "duration": "3:00"},
            {"position": "A2", "title": "Track Two"},
        ],
        "discogs_id": 1,
    }
    TitleDetails.model_validate(found.details)


def test_the_mapping_leaves_out_what_is_missing_or_odd(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    bare = {"id": 2, "title": "Album Two", "year": 0}
    odd = discogs_release(
        3,
        title="t" * 600,
        released="1987-00-00",
        artists=[{"name": "Artist Two*", "anv": "Another Name (3)"}],
        labels=[{"name": "Label One", "catno": "none"}],
        formats=[{"name": "CD", "qty": "1", "descriptions": ["Album"]}],
        genres=["g" * 600] * 150,
        tracklist=[{"title": "x", "type_": "track"}] * 600,
    )
    vendors.json(API, "/releases/2", bare)
    vendors.json(API, "/releases/3", odd)
    first = discogs.fetch(access, "2", fresh=False)
    assert (first.year, first.barcodes, first.image) == (None, [], None)
    assert first.details == {"discogs_id": 2}
    second = discogs.fetch(access, "3", fresh=False)
    assert second.details["release_date"] == "1987"
    assert second.details["artists"] == ["Another Name"]
    assert len(second.name) == 500
    for missing in ("catalogue_number", "discs", "size", "speed", "colour"):
        assert missing not in second.details
    TitleDetails.model_validate(second.details)


@pytest.mark.parametrize("released", ["", "1987-13-00", "1987-02-30", "about 1987", "87"])
def test_a_date_that_is_not_one_is_left_out(
    access: Access, discogs: Discogs, vendors: FakeVendors, released: str
) -> None:
    vendors.json(API, "/releases/1", discogs_release(released=released))
    assert "release_date" not in discogs.fetch(access, "1", fresh=False).details


def test_no_price_is_kept(
    access: Access, discogs: Discogs, vendors: FakeVendors, database: Database
) -> None:
    vendors.json(API, "/releases/1", discogs_release())
    vendors.json(API, "/database/search", discogs_search(discogs_result()))
    discogs.fetch(access, "1", fresh=False)
    discogs.search(access, "text", "album")
    with database.read() as connection:
        stored = [row[0] for row in connection.execute("SELECT body FROM lookup_cache")]
    assert len(stored) == 2
    for body in stored:
        for word in ("price", "for_sale", "community", "want"):
            assert word not in json.dumps(json.loads(body))


def test_fresh_skips_the_cache(access: Access, discogs: Discogs, vendors: FakeVendors) -> None:
    vendors.json(API, "/releases/1", discogs_release())
    first = discogs.fetch(access, "1", fresh=False)
    assert discogs.fetch(access, "1", fresh=False) == first
    assert len(vendors.calls) == 1
    assert discogs.fetch(access, "1", fresh=True) == first
    assert len(vendors.calls) == 2


@pytest.mark.parametrize("reply", [[], {"title": "No id"}, {"id": 1}, {"id": 1, "formats": 2}])
def test_a_reply_of_the_wrong_shape_is_a_failure(
    access: Access, discogs: Discogs, vendors: FakeVendors, reply: object
) -> None:
    vendors.json(API, "/releases/1", reply)
    with pytest.raises(Failed):
        discogs.fetch(access, "1", fresh=False)


def test_bad_searches(access: Access, discogs: Discogs, vendors: FakeVendors) -> None:
    with pytest.raises(BadQuery, match="check digit"):
        discogs.search(access, "barcode", "4006381333932")
    with pytest.raises(BadQuery):
        discogs.search(access, "set_number", "isd 51")
    with pytest.raises(BadQuery):
        discogs.fetch(access, "../users/1", fresh=False)
    assert vendors.calls == []


def test_without_a_key_nothing_answers(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    bare = Access(Web({}, "", FakeClock(), transport=vendors), access.cache)
    for call in (
        lambda: discogs.search(bare, "text", "album"),
        lambda: discogs.fetch(bare, "1", False),
        lambda: DISCOGS.probe(bare.web),
    ):
        with pytest.raises(NotConfigured, match=KEY):
            call()
    assert vendors.calls == []


def test_the_probe_is_one_small_search(access: Access, vendors: FakeVendors) -> None:
    vendors.json(API, "/database/search", discogs_search())
    DISCOGS.probe(access.web)
    [call] = vendors.calls
    assert params(call) == {"barcode": "5012394144777", "per_page": "1"}
