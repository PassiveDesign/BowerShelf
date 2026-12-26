"""Scryfall, against invented replies in the documented shapes."""

import json
from pathlib import Path
from typing import Any

import httpx2
import pytest

from bowershelf.categories.magic import CATEGORY, TitleDetails
from bowershelf.db import Database
from bowershelf.lookups import scryfall
from bowershelf.lookups.cache import Cache
from bowershelf.lookups.contract import Access, BadQuery, Failed, NotFound
from bowershelf.lookups.http import Web
from bowershelf.lookups.scryfall import SCRYFALL, Scryfall
from bowershelf.migrate import migrate
from tests.conftest import FakeClock, FakeVendors
from tests.vendor_replies import card_id, card_list, pictures, scryfall_card, two_sided_card

API = "api.scryfall.com"


@pytest.fixture
def access(tmp_path: Path, vendors: FakeVendors) -> Access:
    migrate(tmp_path / "a.db")
    clock = FakeClock()
    web = Web(
        {},
        "",
        clock,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        transport=vendors,
    )
    return Access(web, Cache(Database(tmp_path / "a.db"), clock))


@pytest.fixture
def provider() -> Scryfall:
    found = CATEGORY.lookups[0].provider
    assert isinstance(found, Scryfall)
    return found


def collection(vendors: FakeVendors, *cards: dict[str, Any]) -> None:
    """Answer with the asked cards that exist, in another order than asked."""

    def answer(request: httpx2.Request) -> httpx2.Response:
        asked = [
            (item["set"], item["collector_number"])
            for item in json.loads(request.content)["identifiers"]
        ]
        assert len(asked) <= 75
        have = [card for card in cards if (card["set"], card["collector_number"]) in asked]
        return httpx2.Response(200, json=card_list(*reversed(have), not_found=[{}]))

    vendors.register("POST", API, "/cards/collection", answer)


def fetch(access: Access, provider: Scryfall, vendors: FakeVendors, reply: dict[str, Any]) -> Any:
    vendors.json(API, f"/cards/{reply['id']}", reply)
    return provider.fetch(access, reply["id"], fresh=False)


def test_a_one_sided_card(access: Access, provider: Scryfall, vendors: FakeVendors) -> None:
    found = fetch(access, provider, vendors, scryfall_card())
    assert (found.ref, found.name, found.year, found.barcodes) == (card_id(1), "Card 1", 2011, [])
    assert found.link == "https://scryfall.com/card/abc/1"
    assert found.image == pictures("front/1")["normal"]
    assert found.details == {
        "set_code": "abc",
        "set_name": "Set One",
        "collector_number": "1",
        "rarity": "rare",
        "mana_cost": "{1}{U}",
        "type_line": "Creature",
        "colours": ["U"],
        "scryfall_id": card_id(1),
    }
    TitleDetails.model_validate(found.details)


def test_a_two_sided_card_uses_its_front_image(
    access: Access, provider: Scryfall, vendors: FakeVendors
) -> None:
    found = fetch(access, provider, vendors, two_sided_card())
    assert found.image == pictures("front/2")["normal"]
    assert found.details["mana_cost"] == "{1}{U}"
    assert found.details["colours"] == ["W", "U", "R"]
    assert [face["name"] for face in found.details["faces"]] == ["Front One", "Back One"]
    assert "mana_cost" not in found.details["faces"][1]
    TitleDetails.model_validate(found.details)


def test_a_split_card_has_faces_and_one_image(
    access: Access, provider: Scryfall, vendors: FakeVendors
) -> None:
    reply = scryfall_card(
        3,
        mana_cost="{R} // {U}",
        card_faces=[{"name": "Left", "mana_cost": "{R}"}, {"name": "Right", "mana_cost": "{U}"}],
    )
    found = fetch(access, provider, vendors, reply)
    assert found.image == pictures("front/3")["normal"]
    assert found.details["mana_cost"] == "{R} // {U}"
    assert len(found.details["faces"]) == 2


def test_a_reversible_card_takes_everything_from_its_faces(
    access: Access, provider: Scryfall, vendors: FakeVendors
) -> None:
    reply = two_sided_card(4, type_line=None, layout="reversible_card")
    found = fetch(access, provider, vendors, reply)
    assert found.details["type_line"] == "Creature // Creature, Other"
    assert found.image == pictures("front/4")["normal"]


@pytest.mark.parametrize("status", ["missing", "placeholder"])
def test_a_card_without_a_picture(
    access: Access, provider: Scryfall, vendors: FakeVendors, status: str
) -> None:
    reply = scryfall_card(5, image_status=status)
    assert fetch(access, provider, vendors, reply).image is None


def test_a_picture_from_elsewhere_is_not_passed_on(
    access: Access, provider: Scryfall, vendors: FakeVendors
) -> None:
    reply = scryfall_card(6, image_uris={"normal": "https://example.test/6.jpg"})
    assert fetch(access, provider, vendors, reply).image is None


@pytest.mark.parametrize(
    ("number", "path"), [("149\u2605", "149%E2%98%85"), ("7d", "7d"), ("a/b?", "a%2Fb%3F")]
)
def test_odd_collector_numbers_are_escaped(
    access: Access, vendors: FakeVendors, number: str, path: str
) -> None:
    vendors.json(API, f"/cards/abc/{path}", scryfall_card(7, collector_number=number))
    assert scryfall.printing(access, "ABC", number).collector_number == number
    assert vendors.urls() == [f"https://{API}/cards/abc/{path}"]


def test_many_printings_are_matched_by_set_and_number_not_place(
    access: Access, vendors: FakeVendors
) -> None:
    star = scryfall_card(1, collector_number="149\u2605")
    letter = scryfall_card(2, collector_number="7d")
    collection(vendors, star, letter)
    pairs = [("ABC", "149\u2605"), ("abc", "nothing"), ("abc", "7d"), ("Abc", "7D")]
    found = scryfall.printings(access, pairs)
    assert {key: card.id for key, card in found.items()} == {
        ("abc", "149\u2605"): card_id(1),
        ("abc", "7d"): card_id(2),
    }
    [call] = vendors.calls
    assert len(json.loads(call.content)["identifiers"]) == 3


def test_160_printings_take_three_calls_and_then_none(access: Access, vendors: FakeVendors) -> None:
    collection(vendors, *(scryfall_card(number) for number in range(1, 161)))
    pairs = [("abc", str(number)) for number in range(1, 161)]
    first = scryfall.printings(access, pairs)
    assert (len(first), len(vendors.calls)) == (160, 3)
    assert scryfall.printings(access, pairs) == first
    assert len(vendors.calls) == 3
    # Cached under the id as well.
    assert scryfall.card(access, card_id(9)).collector_number == "9"
    assert len(vendors.calls) == 3


def test_a_name_search(access: Access, provider: Scryfall, vendors: FakeVendors) -> None:
    reply = card_list(scryfall_card(1), two_sided_card(2), has_more=True)
    vendors.json(API, "/cards/search", reply)
    results = provider.search(access, "text", "card")
    assert results.more and [item.ref for item in results.candidates] == [card_id(1), card_id(2)]
    first = results.candidates[0]
    assert first.detail == "Set One \u00b7 ABC 1 \u00b7 rare \u00b7 2011"
    assert dict(vendors.calls[0].url.params) == {
        "q": "card",
        "unique": "prints",
        "order": "released",
    }
    assert provider.search(access, "text", "card") == results
    assert len(vendors.calls) == 1


def test_nothing_found_is_an_empty_list(
    access: Access, provider: Scryfall, vendors: FakeVendors
) -> None:
    vendors.register("GET", API, "/cards/search", httpx2.Response(404))
    vendors.register("GET", API, "/cards/abc/9", httpx2.Response(404))
    assert provider.search(access, "text", "nothing").candidates == []
    assert provider.search(access, "set_number", " abc  9 ").candidates == []
    with pytest.raises(NotFound):
        scryfall.printing(access, "abc", "9")


def test_set_and_number(access: Access, provider: Scryfall, vendors: FakeVendors) -> None:
    vendors.json(API, "/cards/isd/51", scryfall_card(8, "isd", "51"))
    for text in ("isd 51", "ISD/51"):
        [found] = provider.search(access, "set_number", text).candidates
        assert found.ref == card_id(8)
    assert len(vendors.calls) == 1
    for text in ("isd", "isd 51 extra"):
        with pytest.raises(BadQuery):
            provider.search(access, "set_number", text)


def test_bad_requests_and_replies(access: Access, provider: Scryfall, vendors: FakeVendors) -> None:
    with pytest.raises(BadQuery):
        provider.fetch(access, "../sets", fresh=False)
    with pytest.raises(BadQuery):
        provider.search(access, "barcode", "1")
    assert vendors.calls == []
    vendors.json(API, "/cards/search", {"data": [{"name": "No id"}]})
    with pytest.raises(Failed):
        provider.search(access, "text", "card")


def test_the_probe_and_the_headers(access: Access, vendors: FakeVendors) -> None:
    vendors.json(API, "/cards/isd/51", scryfall_card(8, "isd", "51"))
    SCRYFALL.probe(access.web)
    [call] = vendors.calls
    assert call.headers["accept"] == "application/json"
    assert call.headers["user-agent"].startswith("BowerShelf/")
