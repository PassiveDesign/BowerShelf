"""Invented records for the catalogue tests."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.test_barcodes import EAN8, EAN13, UPCA

__all__ = ["EAN13", "EAN8", "UPCA", "add", "copy", "record_body", "card_body", "playtime"]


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


def playtime(
    app: FastAPI,
    user_id: str,
    title_id: str,
    minutes: int = 90,
    last_played_on: str | None = None,
    ref: str = "10",
    at: datetime = datetime(2026, 1, 1, tzinfo=UTC),
    grew_at: str | None = None,
    record_id: str | None = None,
) -> dict[str, Any]:
    """What an import from Steam would keep about one person and one title."""
    user = SignedInUser(user_id, "first", "First", True, 1, "")
    with app.state.database.write() as connection:
        writer = Writer(connection, user, at, app.state.registry)
        record = {
            **writer.fresh(record_id or str(uuid4())),
            "title_id": title_id,
            "user_id": user_id,
            "source": "steam",
            "ref": ref,
            "minutes": minutes,
            "last_played_on": last_played_on,
            "grew_at": grew_at,
        }
        writer.create("playtime", record)
    return record
