"""CDs: the same provider as vinyl, its own copy fields, and by hand with no key."""

from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient

from bowershelf.categories.cd import CATEGORY, CopyDetails
from bowershelf.categories.releases import ReleaseDetails
from bowershelf.config import Settings
from tests.conftest import Account, FakeVendors
from tests.records import EAN13, add, copy
from tests.vendor_replies import discogs_release, discogs_result, discogs_search

API = "api.discogs.com"
KEY = "BOWERSHELF_DISCOGS_TOKEN"
CD = {"category": "cd", "lookup": "discogs"}
_TITLE = "22222222-2222-4222-8222-222222222222"
_COPY = "33333333-3333-4333-8333-333333333333"
_FORMAT = [{"name": "CD", "qty": "2", "descriptions": ["Album"]}]


def body(name: str = "Disc One", **fields: Any) -> dict[str, Any]:
    details = {"artists": ["Artist One"], "label": "Label One", "genres": ["Jazz"]}
    return {"category": "cd", "name": name, "details": details, "copies": [copy()], **fields}


def test_added_by_hand_with_no_key(
    client: TestClient, account: Account, vendors: FakeVendors
) -> None:
    held = copy(
        details={"media_condition": "NM", "case_condition": "generic", "matrix_runout": "INV-1"}
    )
    made = add(client, body(copies=[held], barcodes=[EAN13]))
    assert made["copies"][0]["details"] == held["details"]
    asked = client.post("/api/v1/lookups/search", json={**CD, "by": "text", "text": "x"})
    assert asked.json()["detail"]["code"] == "lookup_not_configured"
    assert vendors.calls == []


@pytest.mark.parametrize(
    "fields",
    [
        {"details": {"size": '12"'}},
        {"copies": [copy(details={"sleeve_condition": "NM"})]},
        {"details": {"colour": "Red"}},
        {"copies": [copy(details={"case_condition": "bad"})]},
    ],
)
def test_an_unknown_key_or_value_is_refused(
    client: TestClient, account: Account, fields: dict[str, Any]
) -> None:
    assert client.post("/api/v1/titles", json=body(**fields)).status_code == 422


def test_filters_sorts_and_duplicates(client: TestClient, account: Account) -> None:
    add(
        client,
        body(
            "B side",
            details={"artists": ["Zed"], "genres": ["Rock"], "label": "B", "discogs_id": 5},
        ),
    )
    add(
        client,
        body(
            "A side",
            details={"artists": ["Abe"], "genres": ["Jazz"], "label": "A", "discogs_id": 6},
        ),
    )
    listed = client.get("/api/v1/titles", params={"category": "cd", "sort": "artist"}).json()
    assert [item["name"] for item in listed["items"]] == ["A side", "B side"]
    jazz = client.get("/api/v1/titles", params={"category": "cd", "filter": "genre:Jazz"}).json()
    assert [item["name"] for item in jazz["items"]] == ["A side"]
    # Added from a phone, the same release is flagged and both are kept.
    data = {**body("Another", details={"discogs_id": 5}), "copies": [{"id": _COPY, **copy()}]}
    entry = {"type": "title", "id": _TITLE, "data": data}
    reply = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [entry]}
    ).json()
    assert reply["results"][0]["possible_duplicates"] != [], reply


class TestLookup:
    @pytest.fixture
    def settings(self, tmp_path_factory: pytest.TempPathFactory) -> Settings:
        return Settings(config_dir=tmp_path_factory.mktemp("cd"), lookup_keys={KEY: "invented"})

    def test_search_and_fetch_and_compare(
        self, client: TestClient, account: Account, vendors: FakeVendors, settings: Settings
    ) -> None:
        vendors.json(API, "/database/search", discogs_search(discogs_result(format=["CD"])))
        found = client.post("/api/v1/lookups/search", json={**CD, "by": "text", "text": "x"})
        assert [item["ref"] for item in found.json()["candidates"]] == ["1"]
        assert vendors.calls[0].url.params["format"] == "CD"
        vendors.json(API, "/releases/1", discogs_release(1, formats=_FORMAT))
        compared = client.post("/api/v1/lookups/details", json={**CD, "ref": "1"}).json()
        assert compared["format"] == "2 \u00d7 CD, Album"
        fetched = client.post("/api/v1/lookups/fetch", json={**CD, "ref": "1"}).json()
        details = fetched["draft"]["details"]
        assert details["discs"] == 2
        assert "size" not in details and "colour" not in details
        assert list((settings.config_dir / "covers").iterdir()) == []

    def test_odd_and_missing_fields(
        self, client: TestClient, account: Account, vendors: FakeVendors
    ) -> None:
        vendors.register(
            "GET", API, "/releases/2", httpx2.Response(200, json={"id": 2, "title": "Bare"})
        )
        fetched = client.post("/api/v1/lookups/fetch", json={**CD, "ref": "2"}).json()
        assert fetched["draft"]["details"] == {"discogs_id": 2}


def test_the_shapes_are_shared_with_releases() -> None:
    assert CATEGORY.title_details is ReleaseDetails
    assert CopyDetails(case_condition="VG+").case_condition == "VG+"
