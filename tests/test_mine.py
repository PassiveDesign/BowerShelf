"""Sorting and filtering by last played, rating and status.

The cases are in ``web/tests/mine-cases.json``, which the web tests ask of the phone's copy:
server and phone give the same answers (requirement 17).
"""

import json
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.clock import format_time
from tests.conftest import Account, FakeClock
from tests.records import add, copy, playtime, record_body
from tests.test_wishlist import Other, code, other

__all__ = ["other"]

CASES = json.loads(
    (Path(__file__).parents[1] / "web/tests/mine-cases.json").read_text(encoding="utf-8")
)


def _ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json()


def _happen(
    app: FastAPI, people: dict[str, tuple[TestClient, str]], clock: FakeClock
) -> dict[str, str]:
    """Make the titles and let the events happen, a minute apart. The titles' ids by key."""
    first = people["first"][0]
    ids = {}
    for title in CASES["titles"]:
        wanted = title.get("wanted", False)
        body = record_body(
            title["name"],
            id=title["id"],
            category=title["category"],
            details=title["details"],
            copies=[] if wanted else [copy()],
            barcodes=[],
        )
        add(first, {**body, "wishlist": {}} if wanted else body)
        ids[title["key"]] = title["id"]
    versions: dict[tuple[str, str, str], int] = {}
    for event in CASES["events"]:
        clock.advance(minutes=1)
        if "playtime" in event:
            playtime(
                app,
                people[event["who"]][1],
                ids[event["playtime"]],
                event["minutes"],
                event["on"],
                at=clock.now(),
                grew_at=format_time(clock.now()) if event.get("grew") else None,
            )
            continue
        if "play" in event:
            by = [people[who][1] for who in event["by"]]
            body = {"title_id": ids[event["play"]], "played_on": event["on"], "user_ids": by}
            _ok(first.post("/api/v1/plays", json=body), 201)
            continue
        what, field, value = (
            ("rating", "half_stars", event.get("half_stars"))
            if "rate" in event
            else ("status", "status", event.get("value"))
        )
        key = event["rate" if "rate" in event else "status"]
        client = people[event["who"]][0]
        version = versions.get((what, key, event["who"]), 0)
        path = f"/api/v1/titles/{ids[key]}/{what}"
        saved = _ok(client.put(path, json={"version": version, field: value}))
        versions[what, key, event["who"]] = saved["version"]
    return ids


def test_the_shared_cases(
    client: TestClient, app: FastAPI, account: Account, other: Other, clock: FakeClock
) -> None:
    people = {"first": (client, account.user_id), "second": (other.client, other.user_id)}
    ids = _happen(app, people, clock)
    keys = {title_id: key for key, title_id in ids.items()}
    for question in CASES["questions"]:
        who, path = question["as"], question["path"]
        reply = _ok(people[who][0].get(f"/api/v1{path}"))
        found = reply["ids"] if "ids" in reply else [item["id"] for item in reply["items"]]
        assert [keys[one] for one in found] == question["ids"], (who, path)
        if "again" in question:
            assert [keys[one] for one in reply["again"]] == question["again"], (who, path)
        if "last" in question:
            assert reply["last_played"] == question["last"], (who, path)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/titles?play_status=none", "category_required"),
        ("/titles?category=video_game&play_status=paused", "unknown_status"),
        ("/titles?category=vinyl&play_status=none", "unknown_status"),
        ("/pick/titles?category=video_game&play_status=paused", "unknown_status"),
        ("/titles?sort=last_played", "unknown_sort"),
        ("/titles?category=magic&sort=last_played", "unknown_sort"),
        ("/unsorted?category=vinyl", "no_statuses"),
        ("/unsorted?category=gone", "unknown_category"),
    ],
)
def test_what_is_refused(client: TestClient, account: Account, path: str, expected: str) -> None:
    assert code(client.get(f"/api/v1{path}"), 422) == expected


@pytest.mark.parametrize("rated", ["0", "11", "half"])
def test_a_rating_asked_for_is_in_half_stars(
    client: TestClient, account: Account, rated: str
) -> None:
    assert client.get(f"/api/v1/titles?rated={rated}").status_code == 422


def test_sorting_by_rating_needs_no_type(client: TestClient, account: Account) -> None:
    add(client, record_body(id=str(uuid4())))
    assert _ok(client.get("/api/v1/titles?sort=rating"))["total"] == 1
