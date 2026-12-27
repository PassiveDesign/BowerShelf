"""Telling pressings apart, against invented replies."""

from pathlib import Path

import httpx2
import pytest
from fastapi.testclient import TestClient

from bowershelf.categories.vinyl import CATEGORY, CopyDetails
from bowershelf.db import Database
from bowershelf.lookups.cache import Cache
from bowershelf.lookups.contract import Access, Busy, Code
from bowershelf.lookups.discogs import Discogs, clean_notes
from bowershelf.lookups.http import Web
from bowershelf.migrate import migrate
from tests.conftest import Account, FakeClock, FakeVendors
from tests.vendor_replies import (
    BARCODE,
    UPC,
    discogs_release,
    discogs_result,
    discogs_search,
    nine_pressings,
    runout,
)

API = "api.discogs.com"
KEY = "BOWERSHELF_DISCOGS_TOKEN"


@pytest.fixture
def access(tmp_path: Path, vendors: FakeVendors) -> Access:
    migrate(tmp_path / "a.db")
    clock = FakeClock()
    web = Web(
        {KEY: "invented-key"},
        "",
        clock,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        transport=vendors,
    )
    return Access(web, Cache(Database(tmp_path / "a.db"), clock))


@pytest.fixture
def discogs() -> Discogs:
    provider = CATEGORY.lookups[0].provider
    assert isinstance(provider, Discogs)
    return provider


def releases(vendors: FakeVendors, *replies: dict[str, object]) -> None:
    for reply in replies:
        vendors.json(API, f"/releases/{reply['id']}", reply)


def test_nine_releases_with_one_barcode_are_all_offered(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    results = [discogs_result(number) for number in range(1, 10)]
    vendors.json(API, "/database/search", discogs_search(*results))
    found = discogs.search(access, "barcode", BARCODE)
    assert [item.ref for item in found.candidates] == [str(number) for number in range(1, 10)]
    assert all(item.formats == ["Vinyl", "LP"] for item in found.candidates)


@pytest.mark.parametrize("missing", [{"year": 0}, {"year": ""}, {"year": None}])
def test_a_missing_year_is_said_not_blank(
    missing: dict[str, object], access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    results = [discogs_result(number, **missing) for number in range(1, 4)]
    vendors.json(API, "/database/search", discogs_search(*results))
    for item in discogs.search(access, "barcode", BARCODE).candidates:
        assert item.detail.startswith("Year not given \u00b7 Nowhere")
    releases(vendors, discogs_release(1, released="", **missing))
    assert discogs.compare(access, "1").year is None
    assert discogs.compare(access, "1").date == ""
    pasted = discogs.search(access, "release_url", "1")
    assert pasted.candidates[0].detail.startswith("Year not given")


@pytest.mark.parametrize(
    "identifiers", [None, [], [runout("none"), runout("None", kind="Mould SID Code"), runout("")]]
)
def test_a_release_without_codes_has_an_empty_list(
    identifiers: object, access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    releases(vendors, discogs_release(1, identifiers=identifiers))
    assert discogs.compare(access, "1").codes == []


def test_six_variants_a_side_are_all_kept_in_order(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    releases(vendors, nine_pressings()[4])
    codes = discogs.compare(access, "5").codes
    assert [code.text for code in codes] == [
        f"INV-1005-{side}{variant}" for side in "AB" for variant in range(1, 7)
    ]
    assert codes[0].where == "Side A runout, variant 1"
    assert discogs.compare(access, "5").codes == codes  # as kept in the cache


def test_codes_typed_as_barcodes_are_codes_and_never_barcodes(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    releases(vendors, nine_pressings()[5])
    assert discogs.compare(access, "6").codes == [
        Code("INV-1006-A", "", "Barcode"),
        Code("INV-1006-B", "", "Barcode"),
    ]
    draft = discogs.fetch(access, "6", fresh=False)
    assert draft.barcodes == [BARCODE]
    assert "INV-1006" not in repr(draft.details)


def test_the_same_code_on_two_releases_is_on_both(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    releases(vendors, *nine_pressings()[6:8])
    assert discogs.compare(access, "7").codes == discogs.compare(access, "8").codes


def test_the_description_is_optional(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    identifiers = [
        runout("INV-1", "Side A"),
        runout("INV-2"),
        runout("INV-3", kind="Mastering SID Code"),
        runout("INV-4", kind="Label Code"),
        runout("x" * 600, "y" * 300),
    ]
    releases(vendors, discogs_release(1, identifiers=identifiers))
    codes = discogs.compare(access, "1").codes
    assert [(code.text, code.where) for code in codes[:3]] == [
        ("INV-1", "Side A"),
        ("INV-2", ""),
        ("INV-3", ""),
    ]
    assert (len(codes), len(codes[3].text), len(codes[3].where)) == (4, 500, 200)


def test_companies_and_cutters_are_named_once(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    pressed = {"name": "Plant One", "entity_type_name": "Pressed By"}
    releases(
        vendors,
        discogs_release(
            1,
            companies=[
                pressed,
                pressed,
                {"name": "Studio One", "entity_type_name": "Mastered At"},
                {"name": "Owner One", "entity_type_name": "Copyright (c)"},
            ],
            extraartists=[
                {"name": "Person One (2)", "anv": "P. One", "role": "Lacquer Cut By"},
                {"name": "Person Two", "role": "Remastered By"},
                {"name": "Person Three", "role": "Design"},
            ],
        ),
    )
    assert discogs.compare(access, "1").companies == [
        ("Pressed By", "Plant One"),
        ("Mastered At", "Studio One"),
        ("Lacquer Cut By", "P. One"),
        ("Remastered By", "Person Two"),
    ]


def test_notes_are_plain_text() -> None:
    notes = (
        "[b]First[/b] by [a=Artist One] on [l123] [url=https://example.test/x]this page[/url].\r\n"
        "[i]Then[/i] [m=Master One]\x00<script>alert(1)</script> [etched]"
    )
    assert clean_notes(notes) == (
        "First by Artist One on  this page.\nThen Master One<script>alert(1)</script> [etched]"
    )
    assert len(clean_notes("x" * 20_000)) == 10_000


def test_a_429_half_way_is_busy_and_the_loaded_ones_stay_cached(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    first, second, _ = nine_pressings()[:3]
    releases(vendors, first)
    vendors.register("GET", API, f"/releases/{second['id']}", httpx2.Response(429))
    loaded = discogs.compare(access, "1")
    with pytest.raises(Busy) as busy:
        discogs.compare(access, "2")
    assert busy.value.seconds >= 30
    assert discogs.compare(access, "1") == loaded
    assert len(vendors.calls) == 2


def test_choosing_after_the_details_asks_nothing_more(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    releases(vendors, discogs_release(1))
    discogs.compare(access, "1")
    assert discogs.fetch(access, "1", fresh=False).name == "Album One"
    assert len(vendors.calls) == 1


def test_a_scan_asks_once_even_with_a_leading_zero(
    access: Access, discogs: Discogs, vendors: FakeVendors
) -> None:
    vendors.json(API, "/database/search", discogs_search())
    assert discogs.search(access, "scan", "0" + UPC).candidates == []
    [call] = vendors.calls
    assert call.url.params["barcode"] == UPC


def test_matrix_runout_is_kept_and_limited() -> None:
    assert CopyDetails(matrix_runout=" INV-1001-A ").matrix_runout == "INV-1001-A"
    with pytest.raises(ValueError, match="500"):
        CopyDetails(matrix_runout="x" * 501)


def test_details_need_a_key_and_a_lookup_that_compares(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    asked = {"category": "vinyl", "lookup": "discogs", "ref": "1"}
    assert client.post("/api/v1/lookups/details", json=asked).status_code == 409
    other = {"category": "magic", "lookup": "scryfall", "ref": "1"}
    refused = client.post("/api/v1/lookups/details", json=other)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, "bad_lookup")
    assert vendors.calls == []
