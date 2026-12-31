"""Exports: read back, everything that is in use and nothing that is secret."""

import asyncio
import csv
import io
import json
import shutil
import sqlite3
import tracemalloc
import zipfile
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.requests import ClientDisconnect
from starlette.types import Message

from bowershelf import export
from bowershelf.api.export import Download
from bowershelf.categories.registry import MODULES, load_registry
from bowershelf.config import Settings
from bowershelf.photos import process
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import PASSPHRASE, Account, FakeClock, FakeVendors, claim, make_client
from tests.records import add, card_body, copy, playtime, record_body
from tests.test_covers import cover_of
from tests.test_photos import picture, upload
from tests.test_saved_covers import (
    book,
    book_picture,
    described,
    edition,
    game,
    game_pictures,
    make_app,
    thing,
)

FORMULA = '=HYPERLINK("https://example.test")'
NAMES = (
    "Élan Überall",
    "One, Two",
    'The "Quoted" One',
    "Two\nLines",
    FORMULA,
    "'=Already Quoted",
)

RELEASE = [
    "Artists",
    "Label",
    "Catalogue number",
    "Country",
    "Release date",
    "Format",
    "Discs",
]
MORE = ["Genres", "Styles", "Track list", "Discogs ID"]
END = list(export.END)
COLUMNS = {
    "vinyl": [
        *RELEASE,
        "Size",
        "Speed",
        "Colour",
        *MORE,
        "Media condition",
        "Sleeve condition",
        "Matrix / runout",
    ],
    "cd": [*RELEASE, *MORE, "Media condition", "Case condition", "Matrix / runout"],
    "book": [
        "Authors",
        "Publisher",
        "Format",
        "Language",
        "Series",
        "Series number",
        "ISBN",
        "Pages",
        "Publish date",
        "Open Library ID",
        "Condition",
        "Signed",
    ],
    "video_game": [
        "Platform",
        "Region",
        "Developer",
        "Publisher",
        "Release date",
        "Genres",
        "IGDB ID",
        "Steam ID",
        "Completeness",
        "Condition",
        "Digital from",
    ],
    "board_game": [
        "Designers",
        "Publishers",
        "Fewest players",
        "Most players",
        "Play time (minutes)",
        "Minimum age",
        "Edition",
        "Expansion of",
        "BGG ID",
        "Condition",
        "Complete",
        "Sleeved",
    ],
    "magic": [
        "Set code",
        "Set",
        "Collector number",
        "Rarity",
        "Mana cost",
        "Type",
        "Colours",
        "Faces",
        "Scryfall ID",
        "Finish",
        "Language",
        "Condition",
    ],
}


def archive(client: TestClient) -> tuple[zipfile.ZipFile, dict[str, Any]]:
    response = client.get("/api/v1/export/everything.zip")
    assert response.status_code == 200, response.text
    assert response.headers["content-disposition"] == (
        'attachment; filename="bowershelf-2026-01-01.zip"'
    )
    found = zipfile.ZipFile(io.BytesIO(response.content))
    assert found.testzip() is None
    return found, json.loads(found.read("bowershelf.json"))


def table(client: TestClient, category: str) -> tuple[list[str], list[dict[str, str]]]:
    response = client.get(f"/api/v1/export/{category}.csv")
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert response.headers["content-type"].startswith("text/csv")
    reader = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline=""))
    rows = list(reader)
    return list(reader.fieldnames or []), rows


def read_back(cell: str) -> str:
    """What the docs say: drop the one quote that was put in front."""
    return cell[1:] if cell.startswith("'") and export.FORMULA.match(cell[1:]) else cell


@pytest.fixture
def household(client: TestClient, app: FastAPI, account: Account) -> dict[str, Any]:
    """Titles with awkward names, a photo, a wish with a mark, a saved barcode and a bin."""
    person = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    second = client.post("/api/v1/users", json=person).json()["id"]
    shelf = client.post("/api/v1/locations", json={"name": "Shelf, top"}).json()["id"]
    made = [add(client, record_body(name)) for name in NAMES]
    priced = add(
        client,
        record_body(
            "Two Copies",
            details={
                "artists": ["Artist One", "+Two"],
                "track_list": [{"position": "A1", "title": "Song", "duration": "3:00"}],
            },
            copies=[
                copy(location_id=shelf, price_cents=3500, currency="AUD", notes="@home"),
                copy(owner=second, bought_from="-shop"),
            ],
        ),
    )
    shared = next(held for held in priced["copies"] if held["owner"] == "shared")
    photo = upload(client, shared["id"], picture()).json()
    wish = add(
        client,
        record_body(
            "Wanted",
            copies=[],
            wishlist={"priority": 1, "target_price_cents": 1005, "currency": "AUD"},
        ),
    )
    with make_client(app) as other:
        signed = {"username": "second", "password": PASSPHRASE}
        assert other.post("/api/v1/session", json=signed).status_code == 200
        mark = f"/api/v1/wishlist/{wish['wishlist'][0]['id']}/mark"
        assert other.put(mark).status_code == 204
    gone = add(client, record_body("Deleted Title"))
    assert client.delete(f"/api/v1/titles/{gone['id']}?version=1").status_code == 204
    scan = {"type": "scan", "id": str(uuid4()), "data": {"code": "4006381333931", "owner": second}}
    sent = client.post(
        "/api/v1/sync/additions", json={"user_id": account.user_id, "entries": [scan]}
    )
    assert sent.json()["results"][0]["status"] == "added", sent.text
    return {
        "titles": [*made, priced, wish],
        "priced": priced,
        "photo": photo,
        "second": second,
        "shelf": shelf,
    }


def test_everything_reads_back_as_the_api_says(
    client: TestClient, household: dict[str, Any]
) -> None:
    found, document = archive(client)
    assert (document["format"], document["version"]) == ("bowershelf-export", 1)
    assert [person["name"] for person in document["people"]] == ["First", "Second"]
    assert document["locations"] == [{"id": household["shelf"], "name": "Shelf, top"}]
    listed = client.get("/api/v1/titles?limit=200").json()["items"]
    assert [title["name"] for title in document["titles"]] == [title["name"] for title in listed]
    assert len(document["titles"]) == len(household["titles"])
    for title in document["titles"]:
        said = client.get(f"/api/v1/titles/{title['id']}").json()
        for name in ("category", "name", "year", "barcodes", "details", "version", "created_at"):
            assert title[name] == said[name], name
        assert title["category_label"] == "Vinyl"
        assert [c["id"] for c in title["copies"]] == [c["id"] for c in said["copies"]]
        for held, one in zip(title["copies"], said["copies"], strict=True):
            for name in ("quantity", "price_cents", "currency", "notes", "bought_from", "details"):
                assert held[name] == one[name], name
    priced = next(t for t in document["titles"] if t["name"] == "Two Copies")
    first, second = sorted(priced["copies"], key=lambda held: held["owner"] != "Shared")
    assert (first["owner"], first["owner_id"]) == ("Shared", None)
    assert (first["location"], first["price"]) == ("Shelf, top", "35.00")
    assert (second["owner"], second["owner_id"]) == ("Second", household["second"])
    photo_id = household["photo"]["id"]
    [photo] = first["photos"]
    assert photo["file"] == f"photos/{photo_id}.jpg"
    assert found.read(photo["file"]) == client.get(f"/api/v1/photos/{photo_id}?size=large").content
    assert len(found.namelist()) == 2
    wanted = next(t for t in document["titles"] if t["name"] == "Wanted")
    assert wanted["wishlist"] == [
        {
            "person": "First",
            "priority": 1,
            "target_price": "10.05",
            "currency": "AUD",
            "link": None,
            "notes": None,
        }
    ]
    [scan] = document["saved_barcodes"]
    assert (scan["code"], scan["owner"]) == ("4006381333931", "Second")


def test_a_category_reads_back(client: TestClient, household: dict[str, Any]) -> None:
    header, rows = table(client, "vinyl")
    assert header == ["Title", "Year", "Barcodes", *COLUMNS["vinyl"], *END]
    assert len(rows) == len(NAMES) + 2 + 1  # one row for each copy, and one for the wish
    assert sorted({read_back(row["Title"]) for row in rows}) == sorted(
        title["name"] for title in household["titles"]
    )
    assert {row["Title"] for row in rows} >= {f"'{FORMULA}", "''=Already Quoted", "Two\nLines"}
    both = [row for row in rows if row["Title"] == "Two Copies"]
    first, second = sorted(both, key=lambda row: row["Owner"] != "Shared")  # made at one moment
    assert first["Artists"] == "Artist One; +Two"
    assert first["Track list"] == "A1 Song 3:00"
    assert (first["Owner"], first["Location"], first["Price"]) == ("Shared", "Shelf, top", "35.00")
    assert (first["Notes"], first["Photos"], first["Quantity"]) == ("'@home", "1", "1")
    assert (second["Owner"], second["Bought from"], second["Photos"]) == ("Second", "'-shop", "0")
    assert {first["Copy ID"], second["Copy ID"]} == {
        held["id"] for held in household["priced"]["copies"]
    }
    wish = next(row for row in rows if row["Title"] == "Wanted")
    assert (wish["Wanted by"], wish["Owner"], wish["Copy ID"], wish["Price"]) == (
        "First",
        "",
        "",
        "",
    )


def test_each_category_has_its_columns(client: TestClient, account: Account) -> None:
    add(client, card_body())
    for key, columns in COLUMNS.items():
        header, rows = table(client, key)
        assert header == ["Title", "Year", "Barcodes", *columns, *END], key
        assert len(rows) == (1 if key == "magic" else 0)
    assert rows[0]["Quantity"] == "4"
    assert rows[0]["Finish"] == "foil"
    missing = client.get("/api/v1/export/stamps.csv")
    assert (missing.status_code, missing.json()["detail"]["code"]) == (404, "unknown_category")


@pytest.mark.parametrize(
    "text",
    ["=1", "+1", "-1", "@a", "\tx", "\rx", "\nx", "\uff1d1", "\uff0b1", "  =1", "'=1", "' @1"],
)
def test_what_a_spreadsheet_would_run_gets_a_quote(text: str) -> None:
    assert export.safe(text) == f"'{text}"
    assert read_back(export.safe(text)) == text


@pytest.mark.parametrize("text", ["", "a=1", "'quoted'", " 1", "Élan"])
def test_other_text_is_left(text: str) -> None:
    assert export.safe(text) == text


def test_nothing_secret_goes_out(
    client: TestClient, settings: Settings, household: dict[str, Any]
) -> None:
    with sqlite3.connect(settings.config_dir / "bowershelf.db") as connection:
        secrets = [row[0] for row in connection.execute("SELECT password_hash FROM users")]
        secrets += [row[0] for row in connection.execute("SELECT token_hash FROM sessions")]
        assert connection.execute("SELECT COUNT(*) FROM wishlist_marks").fetchone()[0] == 1
    assert len(secrets) >= 4
    found, _ = archive(client)
    texts = [found.read("bowershelf.json").decode()]
    texts += [client.get(f"/api/v1/export/{key}.csv").content.decode() for key in COLUMNS]
    for text in texts:
        for secret in [*secrets, "password", "token", '"username"', "marked", "Deleted Title"]:
            assert secret not in text, secret


def test_what_there_is_and_who_may_ask(
    client: TestClient, app: FastAPI, household: dict[str, Any]
) -> None:
    said = client.get("/api/v1/export").json()
    assert (said["titles"], said["photos"], said["busy"]) == (len(household["titles"]), 1, False)
    assert said["bytes"] > 0
    assert said["categories"][0] == {
        "key": "vinyl",
        "label": "Vinyl",
        "titles": len(household["titles"]),
    }
    with TestClient(app) as stranger:
        for path in ("", "/everything.zip", "/vinyl.csv"):
            assert stranger.get(f"/api/v1/export{path}").status_code == 401


def test_two_at_once_and_no_room(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app.state.exports.take()
    app.state.exports.take()
    busy = client.get("/api/v1/export/everything.zip")
    assert (busy.status_code, busy.json()["detail"]["code"]) == (409, "export_busy")
    assert client.get("/api/v1/export").json()["busy"] is True
    app.state.exports.give_back()
    app.state.exports.give_back()
    real = shutil.disk_usage
    monkeypatch.setattr(shutil, "disk_usage", lambda path: real(path)._replace(free=1000))
    full = client.get("/api/v1/export/vinyl.csv")
    assert (full.status_code, full.json()["detail"]["code"]) == (507, "no_room")
    assert app.state.exports.taken == 0
    assert not list(settings.config_dir.glob(".export-*"))


def test_what_a_killed_run_left_is_removed_at_the_start(tmp_path: Path) -> None:
    (tmp_path / ".export-abc").write_bytes(b"left")
    export.clean_up(tmp_path)
    assert not list(tmp_path.glob(".export-*"))


def many(app: FastAPI, user_id: str, clock: FakeClock, titles: int, photos: int) -> None:
    """Titles with a copy each, and photos, put in without a request for each."""
    user = SignedInUser(user_id, "first", "First", True, 1, "")
    made = process(picture())
    with app.state.database.write() as connection:
        writer = Writer(connection, user, clock.now(), app.state.registry)
        for number in range(titles):
            title_id, copy_id = str(uuid4()), str(uuid4())
            writer.create(
                "title",
                {
                    **writer.fresh(title_id),
                    "category": "vinyl",
                    "name": f"Album {number:05}",
                    "year": None,
                    "details": {"artists": ["Artist"]},
                    "details_version": 1,
                    "barcodes": [],
                    "cover_photo_id": None,
                },
            )
            writer.create(
                "copy",
                {
                    **writer.fresh(copy_id),
                    "title_id": title_id,
                    "owner": "shared",
                    "location_id": None,
                    "quantity": 1,
                    "price_cents": None,
                    "currency": None,
                    "purchase_date": None,
                    "bought_from": None,
                    "notes": None,
                    "details": {},
                    "details_version": 1,
                },
            )
            if number < photos:
                photo_id = str(uuid4())
                app.state.photos.write(photo_id, made)
                record = {**writer.fresh(photo_id), "copy_id": copy_id}
                writer.create("photo", record | {"width": made.width, "height": made.height})


def test_a_large_collection_streams_in_little_memory(
    app: FastAPI,
    settings: Settings,
    account: Account,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    many(app, account.user_id, clock, 5000, 300)
    read: list[str] = []
    real = export.Export.title

    def title(self: export.Export, title_id: str) -> Any:
        read.append(title_id)
        return real(self, title_id)

    monkeypatch.setattr(export.Export, "title", title)
    for kind in ("zip", "csv"):
        read.clear()
        tracemalloc.start()
        try:
            held = export.Export(
                settings.config_dir, app.state.exports, app.state.registry, clock.now()
            )
            if kind == "zip":
                source = export.everything(held, app.state.photos, clock.now())
            else:
                vinyl = load_registry(MODULES).get("vinyl")
                assert vinyl is not None
                tracemalloc.reset_peak()
                source = export.category_csv(held, vinyl)
            assert next(source)
            assert len(read) < 5000, kind
            length = sum(len(piece) for piece in source)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert len(read) == 5000
        assert length > 100_000
        assert peak < 20_000_000, (kind, peak)


@pytest.mark.parametrize("gone_after", [0, 1, 3])
def test_a_phone_that_goes_away_frees_everything(
    app: FastAPI, settings: Settings, account: Account, clock: FakeClock, gone_after: int
) -> None:
    many(app, account.user_id, clock, 20, 5)
    held = export.Export(settings.config_dir, app.state.exports, app.state.registry, clock.now())
    source = export.everything(held, app.state.photos, clock.now())
    response = Download(source, held, "application/zip", "x.zip")
    sent = [0]

    async def send(message: Message) -> None:
        sent[0] += 1
        if sent[0] > gone_after:
            raise OSError("gone")

    async def receive() -> Message:
        return {"type": "http.disconnect"}

    scope = {"type": "http", "asgi": {"spec_version": "2.4"}}
    assert list(settings.config_dir.glob(".export-*"))
    with pytest.raises(ClientDisconnect):
        asyncio.run(response(scope, receive, send))
    assert not list(settings.config_dir.glob(".export-*"))
    assert app.state.exports.taken == 0


def test_saved_covers_are_not_exported(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors
) -> None:
    settings = Settings(
        config_dir=tmp_path,
        lookup_keys={"BOWERSHELF_BGG_TOKEN": "invented"},
        store_covers=("openlibrary", "bgg"),
    )
    app = make_app(settings, clock, vendors)
    edition(vendors)
    book_picture(vendors)
    described(vendors, thing())
    game_pictures(vendors)
    with make_client(app) as client:
        claim(client, app)
        made = [book(client), game(client)]
        while app.state.covers.step():
            pass
        covers_made = [cover_of(client, title)["id"] for title in made]
        found, _ = archive(client)
        texts = [found.read(name).decode() for name in found.namelist() if name.endswith(".json")]
        for category in ("book", "board_game"):
            texts.append(client.get(f"/api/v1/export/{category}.csv").text)
        everything = "\n".join([*texts, *found.namelist()])
    assert len(texts) == 3 and len(covers_made) == 2
    hidden = (*covers_made, "covers", "geekdo", "covers.openlibrary.org", '"source"')
    for word in hidden:
        assert word not in everything, word


def test_plays_ratings_and_statuses_are_in_both_forms(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    person = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    second = client.post("/api/v1/users", json=person).json()["id"]
    game = add(
        client,
        record_body("Played Game", category="video_game", details={"platform": "Console One"}),
    )
    path = f"/api/v1/titles/{game['id']}"
    for day, people in (("2025-05-01", [account.user_id]), ("2025-06-02", [second])):
        body = {"title_id": game["id"], "played_on": day, "user_ids": people}
        assert client.post("/api/v1/plays", json=body).status_code == 201
    with make_client(app) as other:
        signed = {"username": "second", "password": PASSPHRASE}
        assert other.post("/api/v1/session", json=signed).status_code == 200
        other.put(f"{path}/rating", json={"version": 0, "half_stars": 8})
        other.put(f"{path}/status", json={"version": 0, "status": "active"})
        # Taken back: it is in neither export.
        other.put(f"{path}/status", json={"version": 1, "status": None})
    client.put(f"{path}/rating", json={"version": 0, "half_stars": 7})
    client.put(f"{path}/status", json={"version": 0, "status": "finished"})

    _, document = archive(client)
    [title] = document["titles"]
    assert [(p["played_on"], p["people"]) for p in title["plays"]] == [
        ("2025-06-02", ["Second"]),
        ("2025-05-01", ["First"]),
    ]
    assert title["plays"][1]["person_ids"] == [account.user_id]
    assert title["ratings"] == [{"person": "First", "stars": 3.5}, {"person": "Second", "stars": 4}]
    assert title["statuses"] == [{"person": "First", "status": "finished"}]

    header, [row] = table(client, "video_game")
    assert header[-6:-2] == ["Last played", "Times played", "Ratings", "Statuses"]
    assert header[-7] == "Copy ID"
    assert [row[name] for name in header[-6:-2]] == [
        "2025-06-02",
        "2",
        "First: 3.5; Second: 4",
        "First: Finished",
    ]


def test_steam_figures_are_in_both_exports(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    person = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    second = client.post("/api/v1/users", json=person).json()["id"]
    game = add(
        client,
        record_body("Dated Game", category="video_game", details={"platform": "PC"}),
    )
    # Two apps of one game for one person, and another person without a date.
    playtime(app, second, game["id"], minutes=180, ref="10")
    playtime(app, account.user_id, game["id"], 600, "2026-12-03", ref="10")
    playtime(app, account.user_id, game["id"], 150, "2026-11-20", ref="11")

    _, document = archive(client)
    [title] = document["titles"]
    assert sorted((p["person"], p["hours"], p["last_played_on"]) for p in title["playtimes"]) == [
        ("First", 2.5, "2026-11-20"),
        ("First", 10.0, "2026-12-03"),
        ("Second", 3.0, None),
    ]
    assert {p["source"] for p in title["playtimes"]} == {"steam"}
    header, [row] = table(client, "video_game")
    assert header[-2:] == ["Hours on Steam", "Last played on Steam"]
    assert row["Hours on Steam"] == "First: 12.5; Second: 3.0"
    assert row["Last played on Steam"] == "First: 2026-12-03"
    assert row["Last played"] == ""


def test_a_title_with_nothing_to_say_has_empty_columns(
    client: TestClient, account: Account
) -> None:
    add(client, record_body())
    add(client, card_body())
    _, [record] = table(client, "vinyl")
    assert [record[name] for name in END[-6:]] == ["", "0", "", "", "", ""]
    _, [card] = table(client, "magic")
    assert card["Times played"] == ""
