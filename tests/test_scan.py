"""One scan asks each service at most once."""

from collections.abc import Iterator
from dataclasses import replace
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.categories.registry import Registry, RegistryError
from bowershelf.config import Settings
from bowershelf.lookups.contract import Busy, Failed, LookupProblem, NotConfigured, UsedUp
from bowershelf.scan_answers import ScanAnswers
from tests.conftest import FakeClock, FakeVendors, cheap_hasher, claim, make_client
from tests.records import add, record_body
from tests.scan_categories import Services, candidate

ISBN = "9780261103573"
CODE = "4006381333931"
NOTHING = {"asked": False, "label": "Shop", "title": "", "categories": [], "problem": None}


@pytest.fixture
def services() -> Services:
    return Services()


@pytest.fixture
def app(settings: Settings, clock: FakeClock, vendors: FakeVendors, services: Services) -> FastAPI:
    return create_app(
        settings,
        registry=Registry(services.categories()),
        clock=clock,
        hasher=cheap_hasher(),
        transport=vendors,
        background=False,
    )


@pytest.fixture
def signed_in(app: FastAPI) -> Iterator[TestClient]:
    with make_client(app) as client:
        claim(client, app)
        yield client


def scan(client: TestClient, code: str = CODE, **more: object) -> dict[str, Any]:
    reply = client.post("/api/v1/scan", json={"code": code, **more})
    assert reply.status_code == 200, reply.text
    body: dict[str, Any] = reply.json()
    return body


def test_a_prefix_code_goes_to_one_lookup_only(signed_in: TestClient, services: Services) -> None:
    reply = scan(signed_in, ISBN)
    assert services.prefixed.asked == [("scan", ISBN)]
    assert services.shared.asked == [] and services.shop.asked == []
    assert (reply["shop"], reply["by_title"]) == (None, [])


def test_a_wrong_check_digit_asks_nobody(signed_in: TestClient, services: Services) -> None:
    reply = signed_in.post("/api/v1/scan", json={"code": "9780261103574"})
    assert (reply.status_code, reply.json()["detail"]["code"]) == (422, "bad_barcode")
    assert services.prefixed.asked == [] and services.shared.asked == []


def test_a_shared_service_is_asked_once(signed_in: TestClient, services: Services) -> None:
    services.shared.answer = [
        candidate("1", "Round"),
        candidate("2", "Flat"),
        candidate("3", "Both"),
    ]
    reply = scan(signed_in)
    assert services.shared.asked == [("scan", CODE)]
    assert services.prefixed.asked == [] and services.shop.asked == []
    [found] = reply["found"]
    assert found["categories"] == ["round", "square"]
    assert [item["categories"] for item in found["candidates"]] == [
        ["round"],
        [],
        ["round", "square"],
    ]
    assert reply["shop"] == NOTHING
    assert reply["by_title"] == [{"category": "toy", "lookup": "names", "label": "Names"}]


def test_the_shop_is_asked_only_after_a_clean_nothing(
    signed_in: TestClient, services: Services
) -> None:
    services.shop.answer = "Invented Game"
    reply = scan(signed_in)
    assert services.shop.asked == [CODE]
    assert reply["shop"] == {**NOTHING, "asked": True, "title": "Invented Game"}


@pytest.mark.parametrize(("kind", "claiming"), [("Toys", ["toy"]), ("Books", []), ("", [])])
def test_the_shops_category_says_whose_thing_it_is(
    signed_in: TestClient, services: Services, kind: str, claiming: list[str]
) -> None:
    services.shop.answer, services.shop.category = "Invented Game", kind
    assert scan(signed_in)["shop"]["categories"] == claiming
    assert services.shop.asked == [CODE]  # still one call


@pytest.mark.parametrize(
    ("trouble", "code"),
    [
        (NotConfigured("NO_KEY is not set"), "lookup_not_configured"),
        (Busy("Busy", 30), "lookup_busy"),
        (Failed("No"), "lookup_failed"),
    ],
)
def test_the_shop_is_not_asked_after_trouble(
    signed_in: TestClient, services: Services, trouble: LookupProblem, code: str
) -> None:
    services.shared.answer = trouble
    reply = scan(signed_in)
    [found] = reply["found"]
    assert found["problem"]["code"] == code
    assert services.shop.asked == []
    assert reply["shop"] == NOTHING


def test_no_shop_when_told_not_to(signed_in: TestClient, services: Services) -> None:
    assert scan(signed_in, shop=False)["shop"] == NOTHING
    assert services.shop.asked == []


def test_the_shop_can_be_asked_by_itself(signed_in: TestClient, services: Services) -> None:
    services.shop.answer = UsedUp("Shop is used up", 100)
    reply = signed_in.post("/api/v1/scan/shop", json={"code": CODE}).json()
    assert reply["shop"]["problem"] == {
        "code": "lookup_used_up",
        "message": "Shop is used up",
        "seconds": 100,
    }
    assert services.shop.asked == [CODE] and services.shared.asked == []
    assert reply["by_title"][0]["category"] == "toy"


def test_a_remembered_code_asks_nobody(signed_in: TestClient, services: Services) -> None:
    body = {"category": "toy", "name": "Invented Game", "barcodes": [CODE], "details": {}}
    title = signed_in.post("/api/v1/titles", json={**body, "copies": [{"owner": "shared"}]})
    assert title.status_code == 201, title.text
    reply = scan(signed_in)
    assert reply["found"] == [] and reply["shop"] is None
    assert reply["remembered"] == [
        {
            "category": "toy",
            "name": "Invented Game",
            "lookup": None,
            "ref": None,
            "title_id": title.json()["id"],
        }
    ]
    assert services.shared.asked == [] and services.shop.asked == []
    assert scan(signed_in, again=True)["remembered"] == []
    assert services.shared.asked == [("scan", CODE)]


@pytest.mark.parametrize("path", ["/api/v1/scan", "/api/v1/scan/shop"])
def test_scanning_needs_sign_in_and_the_header(path: str, app: FastAPI, services: Services) -> None:
    with TestClient(app, base_url="http://bowershelf.example.test") as stranger:
        assert stranger.post(path, json={"code": CODE}).status_code == 403
        headed = stranger.post(path, json={"code": CODE}, headers={"X-BowerShelf-CSRF": "1"})
        assert headed.status_code == 401
    assert services.shared.asked == [] and services.shop.asked == []


def test_a_scan_lookup_needs_a_provider(services: Services) -> None:
    category = services.categories()[0]
    spec = replace(category.lookups[0], provider=None)
    with pytest.raises(RegistryError, match="no provider"):
        Registry([replace(category, lookups=(spec,))])
    toy = services.categories()[3]
    with pytest.raises(RegistryError, match="unlisted"):
        Registry([replace(toy, vendors=(toy.vendors[0],))])


def scanned_from(client: TestClient, kind: str, code: str = CODE, **more: object) -> None:
    scan(client, code, category=kind, **more)


def test_the_types_own_service_goes_first(signed_in: TestClient, services: Services) -> None:
    services.shared.answer = [candidate("1", "Round")]
    scanned_from(signed_in, "round", ISBN)
    assert services.shared.asked == [("scan", ISBN)] and services.prefixed.asked == []
    services.shop.answer, services.shop.category = "Invented Game", "Toys"
    scanned_from(signed_in, "toy", "5012345678900")
    assert len(services.shared.asked) == 1 and services.shop.asked == ["5012345678900"]


def test_the_others_are_asked_only_after_nothing(signed_in: TestClient, services: Services) -> None:
    scanned_from(signed_in, "round", ISBN)
    assert services.shared.asked == [("scan", ISBN)]
    assert services.prefixed.asked == [("scan", ISBN)] and services.shop.asked == []
    scanned_from(signed_in, "toy")
    assert services.shop.asked == [CODE] and services.shared.asked[-1] == ("scan", CODE)


def test_an_unknown_category_is_as_none(signed_in: TestClient, services: Services) -> None:
    reply = scan(signed_in, ISBN, category="stamps")
    assert services.prefixed.asked == [("scan", ISBN)] and services.shared.asked == []
    assert [one["lookup"] for one in reply["found"]] == ["numbers"]


def test_a_code_scanned_twice_is_asked_once(signed_in: TestClient, services: Services) -> None:
    services.shop.answer = "Invented Game"
    first = scan(signed_in)
    second = scan(signed_in, category="toy")
    assert second["shop"]["title"] == first["shop"]["title"] == "Invented Game"
    assert len(services.shared.asked) == 1 and services.shop.asked == [CODE]
    assert signed_in.post("/api/v1/scan/shop", json={"code": CODE}).status_code == 200
    assert services.shop.asked == [CODE]


def test_trouble_is_not_remembered(signed_in: TestClient, services: Services) -> None:
    services.shared.answer = Busy("Busy", 30)
    scan(signed_in)
    scan(signed_in)
    assert len(services.shared.asked) == 2


def test_again_asks_again(signed_in: TestClient, services: Services) -> None:
    scan(signed_in)
    scan(signed_in, again=True)
    assert len(services.shared.asked) == 2 and services.shop.asked == [CODE, CODE]


def test_answers_are_forgotten_after_an_hour(
    signed_in: TestClient, services: Services, clock: FakeClock
) -> None:
    scan(signed_in)
    clock.advance(minutes=59)
    scan(signed_in)
    assert len(services.shared.asked) == 1
    clock.advance(minutes=1)
    scan(signed_in)
    assert len(services.shared.asked) == 2 and services.shop.asked == [CODE, CODE]


def test_only_so_many_answers_are_held(clock: FakeClock) -> None:
    held = ScanAnswers(clock)
    for number in range(ScanAnswers.MOST + 1):
        held.put("service", str(number), number)
    assert held.get("service", "0") is None
    assert held.get("service", "1") == 1


def test_no_answer_is_written_to_disk(
    signed_in: TestClient, services: Services, settings: Settings
) -> None:
    services.shop.answer = "Unwritten Shop Words"
    services.shared.answer = []
    scan(signed_in)
    kept = b"".join(path.read_bytes() for path in settings.config_dir.rglob("*") if path.is_file())
    assert b"Unwritten Shop Words" not in kept


class TestWithTheRealCategories:
    @pytest.fixture
    def app(self, settings: Settings, clock: FakeClock, vendors: FakeVendors) -> FastAPI:
        return create_app(
            settings,
            clock=clock,
            hasher=cheap_hasher(),
            transport=vendors,
            background=False,
        )

    def test_a_code_nobody_knew_is_found_after_the_game_is_added(
        self, signed_in: TestClient, vendors: FakeVendors
    ) -> None:
        reply = scan(signed_in)  # no key is set, so nothing knows it
        assert reply["remembered"] == []
        added = add(
            signed_in,
            record_body(
                "Invented Towers",
                category="board_game",
                details={"bgg_id": 13},
                barcodes=[CODE],
            ),
        )
        vendors.calls.clear()
        assert scan(signed_in)["remembered"] == [
            {
                "category": "board_game",
                "name": "Invented Towers",
                "lookup": "bgg",
                "ref": "13",
                "title_id": added["id"],
            }
        ]
        assert vendors.calls == []

    def test_a_shop_title_of_another_type_does_not_stop_the_search(
        self, signed_in: TestClient, vendors: FakeVendors
    ) -> None:
        listed = {"title": "Invented Thing", "category": "Electronics > Video Game Consoles"}
        vendors.json("api.upcitemdb.com", "/prod/trial/lookup", {"code": "OK", "items": [listed]})
        reply = scan(signed_in, category="board_game")
        assert reply["shop"]["categories"] == ["video_game"]
        assert [one["lookup"] for one in reply["found"]] == ["discogs"]
        assert [call.url.host for call in vendors.calls] == ["api.upcitemdb.com"]
        same = scan(signed_in, category="video_game")
        assert same["found"] == []
