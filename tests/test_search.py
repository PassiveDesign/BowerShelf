"""Search ignores accents and case, and takes every character literally."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.config import Settings
from bowershelf.search import fold, terms
from tests.conftest import Account, FakeClock, cheap_hasher, claim, make_client
from tests.records import EAN13, UPCA, add, copy, record_body


def found(client: TestClient, q: str, **params: Any) -> list[str]:
    response = client.get("/api/v1/titles", params={"q": q, **params})
    assert response.status_code == 200, response.text
    return sorted(item["name"] for item in response.json()["items"])


@pytest.fixture
def shelf(client: TestClient, account: Account) -> dict[str, dict[str, Any]]:
    bodies = [
        record_body("Café Électrique", details={"artists": ["Björk Straße"]}),
        record_body("Ωμέγα", details={"artists": ["Μέλισσα"]}),
        record_body("100% Live_Set", details={}, copies=[copy(notes="signed Sleeve")]),
        record_body("Coded", details={}, barcodes=[UPCA, EAN13]),
    ]
    return {body["name"]: add(client, body) for body in bodies}


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("cafe", ["Café Électrique"]),
        ("CAFÉ ELEC", ["Café Électrique"]),
        ("strasse", ["Café Électrique"]),
        ("bjork cafe", ["Café Électrique"]),
        ("ωμεγα", ["Ωμέγα"]),
        ("ΜΕΛΙΣΣΑ", ["Ωμέγα"]),
        ("%", ["100% Live_Set"]),
        ("_", ["100% Live_Set"]),
        ("sleeve", ["100% Live_Set"]),
        ("live nothing", []),
        (UPCA, ["Coded"]),
        ("0" + UPCA, ["Coded"]),
        (f"{EAN13[:1]} {EAN13[1:7]}-{EAN13[7:]}", ["Coded"]),
    ],
)
def test_matching(client: TestClient, shelf: dict[str, Any], q: str, expected: list[str]) -> None:
    assert found(client, q) == expected


def test_one_letter_and_nothing(client: TestClient, shelf: dict[str, Any]) -> None:
    assert found(client, "é") == found(client, "e")
    assert "Coded" in found(client, "c")
    assert len(found(client, "  ")) == len(shelf)
    assert client.get("/api/v1/titles", params={"q": "x" * 201}).status_code == 422


def test_terms() -> None:
    assert terms("978 0-261 10357-3") == ("9780261103573",)
    assert terms("Ä b") == ("a", "b")
    assert len(terms("a " * 20)) == 10
    assert fold("É") == "e"


def test_the_text_follows_edits_and_deletes(client: TestClient, shelf: dict[str, Any]) -> None:
    title = shelf["100% Live_Set"]
    item = title["copies"][0]
    saved = client.patch(
        f"/api/v1/copies/{item['id']}", json={"version": 1, "changes": {"notes": None}}
    )
    assert saved.status_code == 200
    assert found(client, "sleeve") == []
    assert client.delete(f"/api/v1/titles/{title['id']}?version=1").status_code == 204
    assert found(client, "live") == []


def test_titles_saved_before_search_are_indexed_at_start(tmp_path: Path) -> None:
    settings = Settings(config_dir=tmp_path)
    first = create_app(settings, clock=FakeClock(), hasher=cheap_hasher())
    with make_client(first) as client:
        claim(client, first)
        add(client, record_body("Older"))
        with first.state.database.write() as connection:
            connection.execute("DELETE FROM title_search")
        assert found(client, "older") == []
        cookies = client.cookies
    second = create_app(settings, clock=FakeClock(), hasher=cheap_hasher())
    with make_client(second) as client:
        client.cookies = cookies
        assert found(client, "older") == ["Older"]
