"""The fixture the phone's offline answers are tested against (web/tests/replica.test.ts)."""

import json
from collections.abc import Callable, Hashable, Iterable
from pathlib import Path
from typing import Any

import pytest

from tests.replica import build

FIXTURE = Path(__file__).parents[1] / "web/tests/replica.json"

Record = dict[str, Any]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> str:
    return build(tmp_path_factory.mktemp("replica"))


def test_two_builds_are_equal(built: str, tmp_path: Path) -> None:
    assert build(tmp_path) == built


def test_the_recorded_answers_are_current(built: str) -> None:
    # If this fails, record it again as the top of tests/replica.py says.
    assert FIXTURE.read_text("utf-8") == built


def test_every_kind_of_tie_is_there(built: str) -> None:
    """In each tie of the server's order, ID order must differ from creation order.

    Otherwise the fixture could not tell the two rules apart.
    """
    data = json.loads(built)
    born: dict[str, int] = {}
    last: dict[str, tuple[str, Record | None]] = {}
    for position, change in enumerate(data["changes"]):
        born.setdefault(change["id"], position)
        last[change["id"]] = (change["type"], change["data"])

    def live(kind: str) -> list[Record]:
        return [record for what, record in last.values() if what == kind and record is not None]

    def tied(
        records: Iterable[Record],
        key: Callable[[Record], Hashable],
        at_least: int = 3,
        also: Callable[[list[Record]], bool] = lambda group: True,
    ) -> bool:
        groups: dict[Hashable, list[Record]] = {}
        for record in records:
            found = key(record)
            if found is not None:
                groups.setdefault(found, []).append(record)
        for group in groups.values():
            ids = [record["id"] for record in group]
            if (
                len(ids) >= at_least
                and also(group)
                and sorted(ids) != sorted(ids, key=born.__getitem__)
            ):
                return True
        return False

    titles, copies = live("title"), live("copy")
    held: dict[str, list[Record]] = {}
    for item in copies:
        held.setdefault(item["title_id"], []).append(item)

    def price(title: Record) -> int | None:
        prices = [
            c["price_cents"] for c in held.get(title["id"], []) if c["price_cents"] is not None
        ]
        return min(prices, default=None)

    assert tied(titles, lambda t: t["name"].lower()), "one name"
    assert tied(titles, lambda t: "none" if t["year"] is None else None), "no year"
    assert tied(titles, lambda t: t["year"]), "one year"
    assert tied(titles, lambda t: "none" if price(t) is None else None), "no price"
    assert tied(titles, price), "one price"
    assert tied(titles, lambda t: t["created_at"]), "one second"
    by_sort = []
    for category in data["categories"]:
        ours = [t for t in titles if t["category"] == category["key"]]
        for sort in category["sorts"]:
            path, _, first = sort["path"].partition("[")

            def value(title: Record, path: str = path, first: str = first) -> Any:
                found = title["details"].get(path)
                return found[0] if first and found else found

            by_sort.append(tied(ours, value))
    assert any(by_sort), "one category sort value"
    unsorted = []
    for category in data["categories"]:
        ours = [t for t in titles if t["category"] == category["key"]]
        for sort in category["sorts"]:
            path = sort["path"].partition("[")[0]

            def missing(title: Record, path: str = path) -> str | None:
                return "none" if title["details"].get(path) is None else None

            unsorted.append(tied(ours, missing))
    assert any(unsorted), "no category sort value"

    assert tied(
        copies,
        lambda c: (c["title_id"], c["created_at"]),
        also=lambda g: len({c["owner"] for c in g}) > 1 and len({c["location_id"] for c in g}) > 1,
    ), "copies of one title"
    wishes = live("wishlist")
    assert tied(wishes, lambda w: (w["user_id"], w["priority"], w["created_at"])), "wishes"
    assert tied(
        wishes,
        lambda w: (w["title_id"], w["created_at"]),
        2,
        lambda g: len({w["user_id"] for w in g}) == 2,
    ), "two people want one title"
    assert tied(live("scan"), lambda s: s["created_at"]), "scans"
    assert tied(live("duplicate"), lambda d: d["created_at"]), "duplicates"
    chosen = {t["cover_photo_id"] for t in titles}
    assert tied(
        live("photo"),
        lambda p: (p["copy_id"], p["created_at"]),
        also=lambda g: not chosen & {p["id"] for p in g},
    ), "photos"
    assert tied(copies, lambda c: (c["title_id"], c["location_id"], c["created_at"])), (
        "copies in one place"
    )
    newest = [{"id": t, "at": max(c["created_at"] for c in group)} for t, group in held.items()]
    assert tied(newest, lambda t: t["at"]), "recent titles"
