"""One invented collection and everything the server says about it.

``web/tests/replica.json`` holds the result: the phone's offline copy is loaded from
``changes`` and must give each recorded reply itself. Make it again with:

    PYTHONPATH=server uv run --locked python -m tests.replica > web/tests/replica.json

IDs are fixed when they are made and never rewritten afterwards, because the server
breaks ties by ID. Times have whole seconds, so records made without moving the clock
are tied on purpose.
"""

import contextlib
import json
import random
import sys
import uuid
from collections.abc import Callable, Iterator
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, cast
from unittest.mock import patch
from uuid import UUID

import httpx2
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.config import Settings
from tests.conftest import PASSPHRASE, FakeClock, FakeVendors, cheap_hasher, claim, make_client
from tests.records import EAN8, EAN13, UPCA, copy, playtime, record_body
from tests.test_covers import album_cover, archive
from tests.test_photos import picture, upload

SEED = 13  # chosen so that tests/test_replica.py finds every kind of tie


@contextlib.contextmanager
def seeded() -> Iterator[Callable[[], str]]:
    """Every ID the server makes comes from one seeded source. Yields it for ours too."""
    numbers = random.Random(SEED)  # noqa: S311 - repeatable, not a secret

    def made() -> UUID:
        return UUID(int=numbers.getrandbits(128), version=4)

    original = uuid.uuid4
    with contextlib.ExitStack() as patches:
        for name, module in sorted(sys.modules.items()):
            if name.startswith("bowershelf") and getattr(module, "uuid4", None) is original:
                patches.enter_context(patch.object(module, "uuid4", made))
        yield lambda: str(made())


def _ok(response: Any, status: int = 200) -> Any:
    assert response.status_code == status, response.text
    return response.json() if response.content else None


class _Home:
    """The two people and what they do."""

    def __init__(
        self, first: TestClient, second: TestClient, ids: Callable[[], str], clock: FakeClock
    ) -> None:
        self.first = first
        self.second = second
        self.app = cast(FastAPI, first.app)
        self.new_id = ids
        self.clock = clock
        self.people: dict[str, str] = {}

    def later(self) -> None:
        self.clock.advance(seconds=10)

    def title(self, body: dict[str, Any], client: TestClient | None = None) -> dict[str, Any]:
        body = {
            "id": self.new_id(),
            **body,
            "copies": [{"id": self.new_id(), **item} for item in body["copies"]],
        }
        if body.get("wishlist") is not None:
            body["wishlist"] = {"id": self.new_id(), **body["wishlist"]}
        made: dict[str, Any] = _ok((client or self.first).post("/api/v1/titles", json=body), 201)
        return made

    def record(self, name: str, details: dict[str, Any], **fields: Any) -> dict[str, Any]:
        return self.title(record_body(name, details=details, **fields))

    def card(self, name: str, number: str, about: dict[str, Any], **held: Any) -> dict[str, Any]:
        return self.title(
            {
                "category": "magic",
                "name": name,
                "details": {"set_code": "abc", "collector_number": number, **about},
                "copies": [copy(**held)],
            }
        )

    def wish(self, client: TestClient, title_id: str, **fields: Any) -> str:
        body = {"id": self.new_id(), "title_id": title_id, **fields}
        return str(_ok(client.post("/api/v1/wishlist", json=body), 201)["id"])

    def queue(self, client: TestClient, person: str, *entries: tuple[str, dict[str, Any]]) -> None:
        body = {
            "user_id": self.people[person],
            "entries": [
                {"type": kind, "id": self.new_id(), "data": data} for kind, data in entries
            ],
        }
        reply = _ok(client.post("/api/v1/sync/additions", json=body))
        assert [item["status"] for item in reply["results"]] == ["added"] * len(entries)

    def delete(self, path: str) -> str:
        record = self.first.delete(f"/api/v1/{path}")
        assert record.status_code == 204, record.text
        return str(record.headers["X-BowerShelf-Deletion-Id"])

    def restore(self, deletion_id: str) -> None:
        _ok(self.first.post(f"/api/v1/bin/{deletion_id}/restore"))


# Something to filter and sort by in each of the other categories.
_OTHERS: tuple[tuple[str, str, dict[str, Any], dict[str, Any]], ...] = (
    (
        "cd",
        "Disc One",
        {"artists": ["Artist C"], "label": "Label C", "genres": ["Jazz"], "styles": ["Bop"]},
        {"media_condition": "NM", "case_condition": "VG", "matrix_runout": "INV-1"},
    ),
    (
        "book",
        "Volume One",
        {
            "authors": ["Writer One"],
            "publisher": "Press One",
            "language": "English",
            "format": "Paperback",
            "series": "Series One",
        },
        {"condition": "good", "signed": "yes"},
    ),
    (
        "video_game",
        "Quest One",
        {
            "platform": "Console One",
            "region": "PAL",
            "developer": "Studio One",
            "genres": ["Puzzle"],
        },
        {"completeness": "complete", "condition": "good"},
    ),
    (
        "board_game",
        "Tableau One",
        {
            "designers": ["Designer One"],
            "publishers": ["Publisher One"],
            "min_players": 2,
            "max_players": 4,
            "play_time": 45,
        },
        {"condition": "new", "complete": "yes", "sleeved": "no"},
    ),
    # What a picker skips or leaves out.
    (
        "board_game",
        "Tableau Two",
        {"min_players": 2, "play_time": 30},
        {"condition": "good"},
    ),
    (
        "board_game",
        "Tableau Three",
        {"min_players": 1, "max_players": 5},
        {"condition": "good"},
    ),
    (
        "board_game",
        "Tableau More",
        {"min_players": 2, "max_players": 6, "play_time": 45, "expansion_of": "Tableau One"},
        {"condition": "new"},
    ),
)


def _collection(home: _Home, covers: Any, vendors: FakeVendors) -> None:
    """About twenty titles, with every kind of tie made on purpose."""
    first, second = home.first, home.second
    me, them = home.people["first"], home.people["second"]
    places = {
        name: str(
            _ok(first.post("/api/v1/locations", json={"id": home.new_id(), "name": name}), 201)[
                "id"
            ]
        )
        for name in ("Shelf A", "crate b", "Attic", "Empty drawer")
    }
    shelf, crate, attic = places["Shelf A"], places["crate b"], places["Attic"]

    home.later()
    # One name in three cases, no year, no price, one artist and label.
    same = {"artists": ["Artist Same"], "label": "Label Same", "genres": ["Rock"]}
    for name in ("Twin", "twin", "TWIN"):
        home.record(name, same, copies=[copy(location_id=attic)])

    home.later()
    # One year and price, and nothing a category sorts by.
    for name in ("Bare One", "Bare Two", "Bare Three"):
        home.record(name, {}, year=1990, copies=[copy(me, price_cents=500)])

    home.later()
    cards: tuple[tuple[str, str, str, list[str], str, str, str | None, int], ...] = (
        ("Card One", "1", "common", ["W"], "foil", "en", "NM", 4),
        ("Card Two", "149\u2605", "rare", ["U", "R"], "nonfoil", "ja", "LP", 1),
        ("card three", "7d", "rare", [], "etched", "en", None, 2),
        ("Card Four", "12", "mythic", ["G"], "foil", "de", "DMG", 1),
    )
    for name, number, rarity, colours, finish, language, condition, quantity in cards:
        held: dict[str, Any] = {"finish": finish, "language": language}
        if condition:
            held["condition"] = condition
        home.card(
            name,
            number,
            {"rarity": rarity, "colours": colours, "type_line": "Creature"},
            owner=them if quantity > 1 else me,
            quantity=quantity,
            location_id=crate,
            price_cents=quantity * 100,
            details=held,
        )

    home.later()
    many = home.record(
        "Many Copies",
        {"artists": ["Zed"], "styles": ["Dub", "Ska"], "release_date": "2001-02-03"},
        year=2001,
        copies=[
            copy(location_id=shelf, price_cents=2500, notes="Signed by the band"),
            copy(me, location_id=shelf, details={"media_condition": "VG+"}),
            copy(them, location_id=shelf, price_cents=900, currency="NZD"),
            copy(me, location_id=crate, purchase_date="2025-12-24", bought_from="A shop"),
            copy(details={"media_condition": "NM", "sleeve_condition": "generic"}),
        ],
    )

    home.later()
    home.record(
        "Caf\u00e9 Stra\u00dfe",
        {"artists": ["Bj\u00f6rk \u00c6gir"], "label": "\u00c9dition", "genres": ["Jazz", "Rock"]},
        year=1975,
        barcodes=[EAN13],
    )
    home.record(
        "\u039f\u0394\u039f\u03a3 \uff11\uff12",
        {"artists": ["artist b"], "label": "label b"},
        year=1975,
        barcodes=[UPCA, EAN8],
        copies=[copy(them, location_id=attic, price_cents=0)],
    )
    home.record("apple", {"artists": ["Artist B"], "label": "Label B"}, year=2010)
    home.record("Banana", {"artists": ["artist a"]}, year=1960)

    home.later()
    archive(vendors)
    pictured = home.record("Vendor Picture", {"artists": ["Artist V"], "discogs_id": 1})
    while covers.step():
        pass
    album_cover(vendors)
    home.record("Album Picture", {"artists": ["Artist V"], "discogs_id": 2})
    while covers.step():
        pass
    plain = home.record("Own Photos", {"artists": ["Artist P"]})

    home.later()
    # By what they are: the server lists copies made together in ID order.
    signed = next(c["id"] for c in many["copies"] if c["notes"] == "Signed by the band")
    bought = next(c["id"] for c in many["copies"] if c["bought_from"] == "A shop")
    photos = [_ok(upload(first, signed, picture()), 201)["id"] for _ in range(3)]
    _ok(upload(first, pictured["copies"][0]["id"], picture()), 201)
    shown = [_ok(upload(first, plain["copies"][0]["id"], picture()), 201) for _ in range(2)]
    home.later()
    change = {"version": 1, "changes": {"cover_photo_id": shown[1]["id"]}}
    _ok(first.patch(f"/api/v1/titles/{plain['id']}", json=change))

    home.later()
    # Three wishes of one person in one second, and both people wanting the same three.
    wanted = [
        home.record(name, {"artists": ["Artist W"]}, copies=[], wishlist={"priority": 2})
        for name in ("Wanted One", "Wanted Two", "Wanted Three")
    ]
    theirs = [home.wish(second, title["id"], priority=2) for title in wanted]
    home.later()
    home.wish(
        second,
        many["id"],
        priority=1,
        target_price_cents=1500,
        link="https://shop.example.test/a",
        notes="A second pressing would do",
    )
    gone_wish = home.wish(first, pictured["id"], priority=3)
    _ok(first.put(f"/api/v1/wishlist/{theirs[0]}/mark"), 204)

    home.later()
    scans = [
        ("scan", {"code": code, "owner": owner, "note": note})
        for code, owner, note in (
            (EAN13, "shared", "Seen at a market"),
            (UPCA, me, None),
            (EAN8, them, "Blue sleeve"),
            (EAN8, "shared", None),
        )
    ]
    home.queue(first, "first", *scans)
    newest_scan = _ok(first.get("/api/v1/scans"))["items"][-1]
    home.delete(f"scans/{newest_scan['id']}?version=1")

    home.later()
    again = record_body("twin", details=same, copies=[{**copy(them), "id": home.new_id()}])
    home.queue(second, "second", ("title", again))
    home.queue(
        second,
        "second",
        ("copy", {"title_id": many["id"], "owner": "shared", "seen": []}),
    )
    flag = next(
        item for item in _ok(first.get("/api/v1/duplicates"))["items"] if item["kind"] == "copy"
    )
    _ok(first.delete(f"/api/v1/duplicates/{flag['id']}?version=1"), 204)

    home.later()
    doomed = home.record("Doomed", {"artists": ["Artist D"]})
    returned = home.record("Returned", {"artists": ["Artist R"]}, year=1999)
    home.delete(f"titles/{doomed['id']}?version=1")
    home.restore(home.delete(f"titles/{returned['id']}?version=1"))
    home.delete(f"copies/{bought}?version=1")
    home.delete(f"wishlist/{gone_wish}?version=1")
    home.delete(f"locations/{places['Empty drawer']}?version=1")
    # A restored record keeps the server's row, so it keeps its place among ties.
    home.restore(home.delete(f"photos/{photos[0]}?version=1"))
    home.restore(home.delete(f"copies/{signed}?version=1"))

    home.later()
    for name in ("Last One", "Last Two", "Last Three", "Last Four"):
        home.record(name, {"artists": ["Artist L"], "label": "Label L"})

    home.later()
    for category, name, details, held in _OTHERS:
        home.title(
            {"category": category, "name": name, "details": details, "copies": [copy(details=held)]}
        )


def _opinions(home: _Home) -> None:
    """Plays, ratings and statuses of both people, with equal dates and ratings among them."""
    first, second = home.first, home.second
    me, them = home.people["first"], home.people["second"]

    def titles(category: str) -> list[str]:
        found = _ok(first.get(f"/api/v1/titles?category={category}&owned=true&limit=200"))
        return [item["id"] for item in found["items"]]

    def play(title_id: str, day: str, *people: str) -> None:
        body = {"title_id": title_id, "played_on": day, "user_ids": list(people)}
        _ok(first.post("/api/v1/plays", json=body), 201)

    def put(client: Any, title_id: str, what: str, **body: Any) -> None:
        _ok(client.put(f"/api/v1/titles/{title_id}/{what}", json=body))

    home.later()
    records, games = titles("vinyl"), titles("video_game")
    for number, title_id in enumerate(records[:6]):
        play(title_id, f"2025-0{1 + number // 2}-10", me)
    play(records[0], "2025-09-09", them, me)
    for number, title_id in enumerate(records[2:8]):
        put(first, title_id, "rating", version=0, half_stars=2 + number // 2 * 3)
    for title_id in records[5:9]:
        put(second, title_id, "rating", version=0, half_stars=7)
    put(first, records[2], "rating", version=1, half_stars=None)
    for title_id in (*titles("book"), *titles("magic")[:2], *titles("board_game")):
        put(first, title_id, "rating", version=0, half_stars=8)
    for number, title_id in enumerate(games):
        put(first, title_id, "status", version=0, status="backlog" if number % 2 == 0 else "active")
        put(second, title_id, "status", version=0, status="finished")
    home.later()
    play(games[0], "2025-11-11", me)
    home.later()
    home.record("Second Game", {"platform": "Console One"}, category="video_game")
    home.record("Third Game", {"platform": "Console One"}, category="video_game")
    put(second, titles("video_game")[0], "status", version=1, status=None)
    home.record(
        "Download Game",
        {"platform": "PC (Microsoft Windows)", "steam_id": 10},
        category="video_game",
        copies=[copy(details={"digital": "steam"})],
    )
    # Steam's figures: newer than every play, older, without a date, and grown since a status.
    games = titles("video_game")
    for number, title_id in enumerate(games):
        playtime(
            home.app,
            me if number % 2 == 0 else them,
            title_id,
            90 * number,
            ("2026-12-01", "2024-02-02", None)[number % 3],
            at=home.clock.now(),
            grew_at="2027-01-01T00:00:00Z" if number == 0 else None,
            record_id=home.new_id(),
        )
    gone = _ok(first.get("/api/v1/plays?limit=1"))["items"][0]
    home.restore(home.delete(f"plays/{gone['id']}?version=1"))
    home.delete(f"plays/{_ok(first.get('/api/v1/plays'))['items'][-1]['id']}?version=1")


def _paths(home: _Home, categories: list[dict[str, Any]]) -> list[str]:
    first = home.first
    me, them = home.people["first"], home.people["second"]
    paths = ["/home", "/users", "/locations", "/locations/counts", "/scans", "/duplicates"]
    for sort in ("name", "created_at", "year", "price"):
        paths += [f"/titles?sort={sort}&order={order}&limit=200" for order in ("asc", "desc")]
    values: dict[str, str] = {}
    for category in categories:
        key = category["key"]
        paths.append(f"/titles?category={key}&limit=200")
        paths.append(f"/recent?category={key}")
        for spec in category["sorts"]:
            paths += [
                f"/titles?category={key}&sort={spec['key']}&order={order}&limit=200"
                for order in ("asc", "desc")
            ]
        for spec in category["filters"]:
            path = f"/categories/{key}/values/{spec['key']}"
            paths.append(path)
            found = _ok(first.get(f"/api/v1{path}"))
            assert found, f"nothing to filter by in {path}"
            values[spec["key"]] = found[0]["value"]
            paths.append(
                f"/titles?category={key}&filter={spec['key']}:{quote(found[0]['value'])}&limit=200"
            )
    paths.append("/titles?category=vinyl&filter=genre:Rock&filter=genre:Jazz&sort=year&order=desc")
    location = _ok(first.get("/api/v1/locations"))
    shelf = next(item["id"] for item in location if item["name"] == "Shelf A")
    for category in categories:
        if category["pick"] is None:
            continue
        key = category["key"]
        offers = f"/pick/offers?category={key}"
        offered = _ok(first.get(f"/api/v1{offers}"))
        asked = f"/pick/titles?category={key}"
        paths += [offers, asked]
        for name in category["pick"]["filters"]:
            value = {"players": "3", "time": "45"}.get(name) or offered["filters"][name][0]
            paths.append(f"{asked}&filter={name}:{quote(value)}")
        paths += [f"{asked}&owner=shared", f"{asked}&location_id={shelf}", f"{asked}&q=one"]
    paths.append(f"/pick/titles?category=board_game&filter=players:3&filter=time:45&owner={me}")
    for query in (
        "owner=shared",
        f"owner={me}",
        f"owner={them}",
        f"location_id={shelf}",
        f"owner={me}&location_id={shelf}",
        "owned=true",
        "owned=false",
        "wishlist=any",
        f"wishlist={me}",
        f"wishlist={them}",
        f"owned=false&wishlist={them}",
        f"barcode={EAN13}",
        f"barcode={UPCA}",
        "q=cafe",
        "q=CAF%C3%89",
        "q=strasse",
        "q=bjork%20edition",
        "q=%CE%BF%CE%B4%CE%BF%CF%82",
        "q=12",
        "q=twin",
        f"q={EAN13[:3]}-{EAN13[3:]}",
        "q=signed%20band",
        "q=second%20pressing",
        "q=nothing-at-all",
        "limit=3&offset=2",
        "limit=5&offset=200",
        "category=magic&q=card&sort=year&order=desc",
    ):
        paths.append(f"/titles?{query}")
    for term in (
        "cafe",
        "strasse",
        "12",
        "twin",
        f"{EAN13[:3]}-{EAN13[3:]}",
        "second%20pressing",
        "nothing-at-all",
    ):
        paths.append(f"/search?q={term}")
    paths += ["/search", "/recent?category=nothing-here"]
    paths += [f"/wishlist?user={person}" for person in (me, them)]
    paths += ["/wishlist"]
    paths += [f"/copies?location_id={place['id']}" for place in location]
    paths += ["/copies?location_id=none", f"/copies?location_id={shelf}&limit=2&offset=1"]
    paths += _mine(categories)
    every = _ok(first.get("/api/v1/titles?limit=200"))["items"]
    paths += [f"/titles/{title['id']}" for title in every]
    return paths


def _mine(categories: list[dict[str, Any]]) -> list[str]:
    """What depends on plays, or on whose rating and status are asked about."""
    paths = [f"/titles?sort=rating&order={order}&limit=200" for order in ("asc", "desc")]
    paths += ["/titles?rated=1&limit=200", "/titles?rated=8&limit=200"]
    for category in categories:
        key = category["key"]
        of = f"/titles?category={key}&limit=200"
        if category["plays"] is not None:
            paths += [f"{of}&sort=last_played&order={order}" for order in ("asc", "desc")]
        paths += [f"{of}&sort=rating&order={order}" for order in ("asc", "desc")]
        paths.append(f"{of}&rated=5")
        if category["pick"] is not None:
            paths.append(f"/pick/titles?category={key}&rated=5")
        if not category["statuses"]:
            continue
        for status in ("none", *(spec["key"] for spec in category["statuses"])):
            paths += [
                f"{of}&play_status={status}",
                f"/pick/titles?category={key}&play_status={status}",
            ]
        paths += [f"/unsorted?category={key}", f"/unsorted?category={key}&q=game&rated=1"]
    return paths


def quote(value: str) -> str:
    return str(httpx2.QueryParams({"v": value}))[2:]


def _unmarked(value: Any) -> Any:
    """Without ``marked_by``, which the phone never has."""
    if isinstance(value, dict):
        return {key: _unmarked(item) for key, item in value.items() if key != "marked_by"}
    if isinstance(value, list):
        return [_unmarked(item) for item in value]
    return value


def _changes(client: TestClient) -> list[dict[str, Any]]:
    changes: list[dict[str, Any]] = []
    since = "0"
    while True:
        page = _ok(client.get(f"/api/v1/sync?limit=500&since={since}"))
        changes += page["changes"]
        since = page["next"]
        if not page["has_more"]:
            return changes


def _lines(items: list[Any]) -> str:
    return ",\n".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in items)


def build(folder: Path) -> str:
    """Make the collection in an empty folder and return the fixture's text."""
    clock = FakeClock()
    vendors = FakeVendors()
    with seeded() as new_id:
        app = create_app(
            Settings(config_dir=folder),
            clock=clock,
            hasher=cheap_hasher(),
            transport=vendors,
            sleep=lambda seconds: clock.advance(seconds=seconds),
            background=False,
        )
        with make_client(app) as first, make_client(app) as second:
            home = _Home(first, second, new_id, clock)
            home.people["first"] = claim(first, app).user_id
            person = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
            home.people["second"] = _ok(first.post("/api/v1/users", json=person), 201)["id"]
            sign_in = {"username": "second", "password": PASSPHRASE}
            _ok(second.post("/api/v1/session", json=sign_in))
            _collection(home, app.state.covers, vendors)
            _opinions(home)

            categories = _ok(first.get("/api/v1/categories"))
            replies = [
                {"as": home.people[name], "path": path, "reply": _unmarked(_ok(client.get(url)))}
                for name, client, path in [
                    *(("first", first, path) for path in _paths(home, categories)),
                    *(("second", second, path) for path in _mine(categories)),
                    ("second", second, "/wishlist"),
                    ("second", second, "/home"),
                ]
                for url in (f"/api/v1{path}",)
            ]
            head = {
                "people": _ok(first.get("/api/v1/users")),
                "categories": categories,
                "settings": _ok(first.get("/api/v1/settings")),
            }
            changes = _changes(first)
    start = json.dumps(head, ensure_ascii=False, separators=(",", ":"))[:-1]
    return f'{start},\n"changes":[\n{_lines(changes)}\n],\n"replies":[\n{_lines(replies)}\n]}}\n'


def main() -> None:
    with TemporaryDirectory() as folder:
        sys.stdout.write(build(Path(folder)))


if __name__ == "__main__":
    main()
