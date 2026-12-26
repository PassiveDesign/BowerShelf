"""Invented records for the catalogue tests."""

from typing import Any

from fastapi.testclient import TestClient

from tests.test_barcodes import EAN8, EAN13, UPCA

__all__ = ["EAN13", "EAN8", "UPCA", "add", "copy", "record_body", "card_body"]


def copy(owner: str = "shared", **fields: Any) -> dict[str, Any]:
    return {"owner": owner, **fields}


def record_body(name: str = "Album One", **fields: Any) -> dict[str, Any]:
    return {
        "category": "vinyl",
        "name": name,
        "details": {"artists": ["Artist One"], "label": "Label One"},
        "copies": [copy()],
        **fields,
    }


def card_body(name: str = "Card One", **fields: Any) -> dict[str, Any]:
    return {
        "category": "magic",
        "name": name,
        "details": {"set_code": "ABC", "collector_number": "149\u2605"},
        "copies": [copy(quantity=4, details={"finish": "foil"})],
        **fields,
    }


def add(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/api/v1/titles", json=body)
    assert response.status_code == 201, response.text
    created: dict[str, Any] = response.json()
    return created
