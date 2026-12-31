"""A whole import from Steam, over HTTP. Every account, game and number is invented."""

import logging
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.categories.video_game import steam as steam_module
from bowershelf.config import Settings
from tests.bgg_fake import drain
from tests.conftest import (
    PASSPHRASE,
    FakeClock,
    FakeVendors,
    cheap_hasher,
    claim,
    make_client,
)
from tests.records import add, copy
from tests.steam_fake import ACCOUNT, APP_KEY, CUSTOM, OTHER, Catalogue, Steam, game, listing

JOBS = "/api/v1/imports/jobs"
PC = "PC (Microsoft Windows)"
KEYS = {
    "BOWERSHELF_STEAM_API_KEY": APP_KEY,
    "BOWERSHELF_IGDB_CLIENT_ID": "invented-id",
    "BOWERSHELF_IGDB_CLIENT_SECRET": "sesame-7",
}
SECTIONS = ("removed", "apart", "left_out", "choose", "joined", "unmatched", "new")
TICKED = ("joined", "unmatched", "new")
PLAYED = 1_600_000_000  # 2020-09-13


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys=KEYS)


@pytest.fixture
def steam(vendors: FakeVendors) -> Steam:
    return Steam(vendors)


@pytest.fixture
def igdb(vendors: FakeVendors) -> Catalogue:
    return Catalogue(vendors)


@dataclass
class Person:
    """One person and their way through an import."""

    app: FastAPI
    client: TestClient
    clock: FakeClock
    id: str
    account: str = ACCOUNT
    job: str = ""

    def start(self, expect: int = 201, **body: Any) -> dict[str, Any]:
        self.job = str(uuid4())
        sent = {
            "id": self.job,
            "category": "video_game",
            "importer": "steam",
            "account": self.account,
            "owner": self.id,
            "agreed": True,
            **body,
        }
        reply = self.client.post(JOBS, json=sent)
        assert reply.status_code == expect, reply.text
        result: dict[str, Any] = reply.json()
        return result

    def current(self) -> dict[str, Any]:
        result: dict[str, Any] = self.client.get(f"{JOBS}/current").json()
        return result

    def preview(self) -> dict[str, Any]:
        reply = self.client.get(f"{JOBS}/{self.job}/preview")
        assert reply.status_code == 200, reply.text
        result: dict[str, Any] = reply.json()
        return result

    def look(self, **body: Any) -> dict[str, Any]:
        """Start, let it finish, and look."""
        self.start(**body)
        drain(self.app, self.clock, steps=2000)
        job = self.current()
        assert job["state"] == "ready", job
        return self.preview()

    def confirm(self, preview: dict[str, Any], expect: int = 201, **body: Any) -> dict[str, Any]:
        sent = {"digest": preview["digest"], "add": ticked(preview), **body}
        reply = self.client.post(f"{JOBS}/{self.job}/confirm", json=sent)
        assert reply.status_code == expect, reply.text
        result: dict[str, Any] = reply.json()
        return result

    def bring(self, **body: Any) -> dict[str, Any]:
        """A whole import with the ticks left as they come."""
        return self.confirm(self.look(), **body)

    def titles(self, query: str = "") -> list[dict[str, Any]]:
        found = self.client.get(f"/api/v1/titles?category=video_game&limit=200{query}")
        assert found.status_code == 200, found.text
        items: list[dict[str, Any]] = found.json()["items"]
        return items

    def title(self, name: str) -> dict[str, Any]:
        found = self.titles(f"&q={name}")
        [summary] = [one for one in found if one["name"] == name]
        result: dict[str, Any] = self.client.get(f"/api/v1/titles/{summary['id']}").json()
        return result


def ticked(preview: dict[str, Any]) -> list[int]:
    return [row["line"] for name in TICKED for row in preview[name]]


def names(preview: dict[str, Any], section: str) -> list[str]:
    return [row["name"] for row in preview[section]]


def status_of(title: dict[str, Any], user: str) -> str | None:
    return next((s["status"] for s in title["statuses"] if s["user_id"] == user), None)


def hours_of(title: dict[str, Any], user: str) -> list[tuple[str, int, str | None]]:
    return [
        (one["ref"], one["minutes"], one["last_played_on"])
        for one in title["playtimes"]
        if one["user_id"] == user
    ]


def rows_of(app: FastAPI, table: str) -> int:
    with app.state.database.read() as connection:
        found = connection.execute(f"SELECT COUNT(*) FROM {table}")  # noqa: S608 - a test
        return int(found.fetchone()[0])


@pytest.fixture
def first(app: FastAPI, clock: FakeClock) -> Iterator[Person]:
    with make_client(app) as client:
        yield Person(app, client, clock, claim(client, app).user_id)


@pytest.fixture
def second(app: FastAPI, clock: FakeClock, first: Person) -> Iterator[Person]:
    person = {"username": "second", "display_name": "Second", "password": PASSPHRASE}
    made = first.client.post("/api/v1/users", json=person).json()["id"]
    with make_client(app) as client:
        signed = {"username": "second", "password": PASSPHRASE}
        assert client.post("/api/v1/session", json=signed).status_code == 200
        yield Person(app, client, clock, made, account=OTHER)


@pytest.fixture
def library(steam: Steam, igdb: Catalogue) -> Steam:
    """Two games IGDB knows, one never played and one played, for both accounts."""
    igdb.knows(10)
    igdb.knows(20)
    steam.libraries[ACCOUNT] = listing(game(10), game(20, 90, PLAYED))
    steam.libraries[OTHER] = listing(game(10, 30), game(20))
    return steam


def test_an_old_app_is_told_to_reload(first: Person, library: Steam) -> None:
    reply = first.start(422, agreed=False)
    assert reply["detail"]["code"] == "update_needed"
    assert library.calls == []


def test_only_your_own_games(first: Person, second: Person, library: Steam) -> None:
    assert first.start(422, owner=second.id)["detail"]["code"] == "own_only"
    assert first.start(422, owner="shared")["detail"]["code"] == "own_only"


def test_a_game_comes_in_as_your_own_digital_copy(first: Person, library: Steam) -> None:
    preview = first.look()
    assert names(preview, "new") == ["Invented Game 10", "Invented Game 20"]
    assert preview["untimed"] is False
    result = first.confirm(preview)
    assert (result["titles_added"], result["backlog"], result["unmatched"]) == (2, 1, 0)
    title = first.title("Catalogued Game 20")
    assert title["details"]["platform"] == PC
    assert title["details"]["steam_id"] == 20
    [held] = title["copies"]
    assert (held["owner"], held["details"]) == (first.id, {"digital": "steam"})
    assert held["location_id"] is None
    # Asked twice, the answer is the same and nothing is written again.
    assert first.confirm(preview) == result
    assert rows_of(first.app, "copies") == 2


def test_a_boxed_game_gets_a_digital_copy_and_no_second_title(
    first: Person, library: Steam
) -> None:
    body = {
        "category": "video_game",
        "name": "My Own Name",
        "details": {"platform": "PC", "igdb_id": 1010},
        "copies": [copy(first.id, details={"completeness": "boxed"})],
    }
    boxed = add(first.client, body)
    preview = first.look()
    assert names(preview, "joined") == ["Invented Game 10"]
    result = first.confirm(preview)
    assert (result["titles_added"], result["joined"]) == (1, 1)
    title = first.title("My Own Name")
    assert title["id"] == boxed["id"]
    assert sorted(held["details"].get("digital", "boxed") for held in title["copies"]) == [
        "boxed",
        "steam",
    ]
    assert title["details"] == {"platform": "PC", "igdb_id": 1010, "steam_id": 10}


def test_another_platform_stays_its_own_title(first: Person, library: Steam) -> None:
    body = {
        "category": "video_game",
        "name": "Catalogued Game 10",
        "details": {"platform": "Console One", "igdb_id": 1010},
        "copies": [copy()],
    }
    add(first.client, body)
    first.bring()
    assert [one["name"] for one in first.titles()].count("Catalogued Game 10") == 2


def test_two_people_make_one_title_and_two_copies(
    first: Person, second: Person, library: Steam
) -> None:
    first.bring()
    preview = second.look()
    assert names(preview, "joined") == ["Invented Game 10", "Invented Game 20"]
    second.confirm(preview)
    assert len(first.titles()) == 2
    title = first.title("Catalogued Game 10")
    assert sorted(held["owner"] for held in title["copies"]) == sorted([first.id, second.id])


def test_the_sections_and_their_counts(first: Person, library: Steam, igdb: Catalogue) -> None:
    igdb.knows(30, 31, 32)  # two main games
    library.libraries[ACCOUNT] = listing(
        game(10),
        game(30),
        game(40),
        game(50, name="Invented Game Demo"),
        game(60),
    )
    igdb.knows(60)
    igdb.games[1060]["game_type"] = 13  # a pack
    body = {
        "category": "video_game",
        "name": "Invented Game 40",
        "details": {"platform": "PC"},
        "copies": [copy()],
    }
    add(first.client, body)
    preview = first.look()
    assert {name: preview["counts"][name] for name in SECTIONS} == {
        "removed": 0,
        "apart": 2,
        "left_out": 0,
        "choose": 2,
        "joined": 0,
        "unmatched": 0,
        "new": 1,
    }
    assert names(preview, "apart") == ["Invented Game Demo", "Invented Game 60"]
    two, namesake = preview["choose"]
    assert [one["id"] for one in two["options"]] == ["igdb:31", "igdb:32", "own"]
    assert [one["id"].split(":")[0] for one in namesake["options"]] == ["title", "own"]
    # A row with choices needs one, and only one that was offered.
    lines = [two["line"], namesake["line"]]
    for choices in ({}, {two["line"]: "igdb:99", namesake["line"]: "own"}):
        refused = first.confirm(preview, 422, add=lines, choices=choices)
        assert refused["detail"]["code"] == "bad_selection"
    chosen = {two["line"]: "igdb:32", namesake["line"]: namesake["options"][0]["id"]}
    result = first.confirm(preview, add=lines, choices=chosen)
    assert (result["titles_added"], result["joined"]) == (1, 1)
    assert first.title("Catalogued Game 30")["details"]["igdb_id"] == 32
    assert first.title("Invented Game 40")["details"]["steam_id"] == 40


def test_what_was_unticked_is_apart_next_time_and_can_be_ticked(
    first: Person, library: Steam
) -> None:
    preview = first.look()
    kept = [preview["new"][1]["line"]]
    first.confirm(preview, add=kept)
    again = first.look()
    assert (names(again, "left_out"), ticked(again)) == (["Invented Game 10"], [])
    first.confirm(again, add=[again["left_out"][0]["line"]])
    assert len(first.titles()) == 2
    assert rows_of(first.app, "import_skips") == 0


def test_hours_are_per_person_and_not_plays(first: Person, second: Person, library: Steam) -> None:
    first.bring()
    second.bring()
    title = first.title("Catalogued Game 20")
    assert hours_of(title, first.id) == [("20", 90, "2020-09-13")]
    assert hours_of(title, second.id) == [("20", 0, None)]
    assert title["plays"] == []
    [listed] = [one for one in first.titles() if one["name"] == "Catalogued Game 20"]
    assert listed["summary"]["last_played"] == "2020-09-13"


def test_no_time_played_gets_backlog_and_time_played_none(
    first: Person, steam: Steam, igdb: Catalogue
) -> None:
    for number in (1, 2, 3, 4):
        igdb.knows(number)
    steam.libraries[ACCOUNT] = listing(game(1), game(2, 5), game(3, 0, PLAYED), game(4, None))
    assert first.bring()["backlog"] == 1
    found = {
        number: status_of(first.title(f"Catalogued Game {number}"), first.id)
        for number in (1, 2, 3, 4)
    }
    assert found == {1: "backlog", 2: None, 3: None, 4: None}


def test_a_status_already_set_or_cleared_stays(first: Person, library: Steam) -> None:
    for name, igdb_id, status in (("Said", 1010, "finished"), ("Unsaid", 1020, None)):
        details = {"platform": PC, "igdb_id": igdb_id}
        body = {"category": "video_game", "name": name, "details": details, "copies": [copy()]}
        title = add(first.client, body)
        path = f"/api/v1/titles/{title['id']}/status"
        assert first.client.put(path, json={"version": 0, "status": "finished"}).status_code == 200
        if status is None:
            cleared = first.client.put(path, json={"version": 1, "status": None})
            assert cleared.status_code == 200
    library.libraries[ACCOUNT] = listing(game(10), game(20))
    assert first.bring()["backlog"] == 0
    assert status_of(first.title("Said"), first.id) == "finished"
    assert status_of(first.title("Unsaid"), first.id) is None


def test_a_library_with_no_playing_time_goes_to_backlog_unless_unticked(
    first: Person, second: Person, library: Steam
) -> None:
    library.libraries[ACCOUNT] = library.libraries[OTHER] = listing(game(10), game(20))
    preview = first.look()
    assert preview["untimed"] is True
    assert first.confirm(preview)["backlog"] == 2
    assert second.bring(backlog=False)["backlog"] == 0
    assert status_of(first.title("Catalogued Game 10"), second.id) is None


def test_importing_twice_changes_nothing(first: Person, library: Steam) -> None:
    first.bring()
    before = (rows_of(first.app, "changes"), rows_of(first.app, "history"))
    preview = first.look()
    assert preview["counts"]["same"] == 2 and ticked(preview) == []
    result = first.confirm(preview)
    assert (result["titles_added"], result["backlog"], result["refreshed"]) == (0, 0, 0)
    assert (rows_of(first.app, "changes"), rows_of(first.app, "history")) == before


def test_edits_by_hand_survive_a_second_import(
    first: Person, library: Steam, clock: FakeClock
) -> None:
    first.bring()
    title = first.title("Catalogued Game 10")
    path = f"/api/v1/titles/{title['id']}"
    changed = first.client.patch(
        path,
        json={"version": title["version"], "changes": {"name": "Mine", "details": {"region": "X"}}},
    )
    assert changed.status_code == 200, changed.text
    [held] = title["copies"]
    noted = first.client.patch(
        f"/api/v1/copies/{held['id']}",
        json={"version": held["version"], "changes": {"notes": "Kept"}},
    )
    assert noted.status_code == 200, noted.text
    assert first.client.post("/api/v1/plays", json={"title_id": title["id"]}).status_code == 201
    rating = first.client.put(f"{path}/rating", json={"version": 0, "half_stars": 9})
    status = first.client.put(f"{path}/status", json={"version": 1, "status": "finished"})
    assert (rating.status_code, status.status_code) == (200, 200)
    before = first.client.get(path).json()

    clock.advance(days=1)
    library.libraries[ACCOUNT] = listing(
        game(10, 120, PLAYED, name="Renamed at Steam"), game(20, 90, PLAYED), game(70)
    )
    result = first.bring()
    assert (result["titles_added"], result["refreshed"]) == (1, 1)
    after = first.client.get(path).json()
    for field in ("name", "details", "copies", "plays", "ratings", "statuses"):
        assert after[field] == before[field], field
    assert hours_of(after, first.id) == [("10", 120, "2020-09-13")]
    # Played since it was put in the Backlog: nothing to say, as it is finished now.
    assert first.client.get("/api/v1/unsorted?category=video_game").json()["again"] == []


def test_a_game_in_backlog_that_grew_is_offered_again(
    first: Person, library: Steam, clock: FakeClock
) -> None:
    first.bring()
    clock.advance(days=1)
    library.libraries[ACCOUNT] = listing(game(10, 5), game(20, 90, PLAYED))
    first.bring()
    again = first.client.get("/api/v1/unsorted?category=video_game").json()["again"]
    assert again == [first.title("Catalogued Game 10")["id"]]


def test_hours_never_go_down(first: Person, library: Steam) -> None:
    first.bring()
    library.libraries[ACCOUNT] = listing(game(10), game(20, 0))
    assert first.bring()["refreshed"] == 0
    assert hours_of(first.title("Catalogued Game 20"), first.id) == [("20", 90, "2020-09-13")]


def test_a_deleted_game_is_asked_about(first: Person, library: Steam) -> None:
    first.bring()
    title = first.title("Catalogued Game 10")
    gone = first.client.delete(f"/api/v1/titles/{title['id']}?version={title['version']}")
    assert gone.status_code == 204
    preview = first.look()
    assert (names(preview, "removed"), ticked(preview)) == (["Invented Game 10"], [])
    first.confirm(preview)
    assert [one["name"] for one in first.titles()] == ["Catalogued Game 20"]
    preview = first.look()
    first.confirm(preview, add=[preview["removed"][0]["line"]])
    back = first.title("Catalogued Game 10")
    assert len(back["copies"]) == 1
    assert first.look()["counts"]["same"] == 2


def test_a_game_deleted_by_the_other_person_is_asked_about_too(
    first: Person, second: Person, library: Steam
) -> None:
    first.bring()
    for summary in first.titles():
        path = f"/api/v1/titles/{summary['id']}?version={summary['version']}"
        assert first.client.delete(path).status_code == 204
    preview = second.look()
    assert (preview["counts"]["removed"], ticked(preview)) == (2, [])


def test_a_game_gone_from_steam_is_listed_and_stays(first: Person, library: Steam) -> None:
    first.bring()
    library.libraries[ACCOUNT] = listing(game(20, 90, PLAYED))
    preview = first.look()
    assert preview["missing"] == [{"name": "Invented Game 10"}]
    first.confirm(preview)
    assert len(first.titles()) == 2
    # A reply that was cut short says nothing about what it left out.
    library.libraries[ACCOUNT] = listing(game(20, 90, PLAYED), count=2)
    short = first.look()
    assert short["missing"] == [] and "Some are missing" in short["notes"][0]


def test_two_apps_of_one_game(first: Person, steam: Steam, igdb: Catalogue) -> None:
    igdb.knows(10, 500)
    igdb.knows(11, 500)
    steam.libraries[ACCOUNT] = listing(game(10, 60), game(11, 30, PLAYED))
    result = first.bring()
    assert (result["titles_added"], result["joined"], result["backlog"]) == (1, 0, 0)
    title = first.title("Catalogued Game 10")
    assert len(title["copies"]) == 1
    assert hours_of(title, first.id) == [("10", 60, None), ("11", 30, "2020-09-13")]
    assert first.look()["counts"]["same"] == 2


def test_an_unmatched_game_comes_in_under_steams_name(
    first: Person, steam: Steam, igdb: Catalogue
) -> None:
    steam.libraries[ACCOUNT] = listing(game(10, 5))
    preview = first.look()
    assert preview["unmatched"][0]["reason"] == "IGDB has no details for this game"
    assert first.confirm(preview)["unmatched"] == 1
    title = first.title("Invented Game 10")
    assert title["details"] == {"platform": PC, "steam_id": 10}
    with first.app.state.database.read() as connection:
        [job] = connection.execute("SELECT state, ref FROM match_jobs").fetchall()
    assert (job["state"], job["ref"]) == ("unknown", "10")


@pytest.mark.parametrize("trouble", ["away", "busy", "no key"])
def test_igdb_away_keeps_the_games(
    tmp_path: Path, clock: FakeClock, vendors: FakeVendors, trouble: str
) -> None:
    steam, igdb = Steam(vendors), Catalogue(vendors)
    steam.libraries[ACCOUNT] = listing(*(game(number) for number in range(1, 301)))
    igdb.status = {"away": 500, "busy": 429, "no key": 200}[trouble]
    keys = {"BOWERSHELF_STEAM_API_KEY": APP_KEY} if trouble == "no key" else KEYS
    app = create_app(
        Settings(config_dir=tmp_path / trouble, lookup_keys=keys),
        clock=clock,
        hasher=cheap_hasher(),
        transport=vendors,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        background=False,
    )
    with make_client(app) as client:
        person = Person(app, client, clock, claim(client, app).user_id)
        preview = person.look()
        assert preview["counts"]["unmatched"] == 300
        assert person.confirm(preview)["unmatched"] == 300
    with app.state.database.read() as connection:
        states = connection.execute("SELECT state, COUNT(*) FROM match_jobs GROUP BY 1").fetchall()
    assert [tuple(row) for row in states] == [("waiting", 300)]


@pytest.mark.parametrize(
    ("reply", "code"),
    [({"response": {}}, "hidden"), ({"response": {"game_count": 0}}, "hidden")],
)
def test_a_hidden_account_says_where_to_change_it(
    first: Person, library: Steam, reply: Any, code: str
) -> None:
    library.libraries[ACCOUNT] = reply
    first.start()
    drain(first.app, first.clock)
    job = first.current()
    assert (job["state"], job["code"]) == ("failed", code)
    assert "Privacy Settings" in job["message"]
    assert rows_of(first.app, "titles") == 0


@pytest.mark.parametrize("state", ["asking", "details", "ready"])
def test_a_restart_in_each_state(
    first: Person,
    library: Steam,
    settings: Settings,
    clock: FakeClock,
    vendors: FakeVendors,
    state: str,
) -> None:
    first.start()
    if state != "asking":
        first.app.state.import_jobs.step()  # the list is in
        assert first.current()["state"] == "details"
    if state == "ready":
        drain(first.app, clock)
    again = create_app(
        settings, clock=clock, hasher=cheap_hasher(), transport=vendors, background=False
    )
    with make_client(again) as client:
        signed = {"username": "first", "password": PASSPHRASE}
        assert client.post("/api/v1/session", json=signed).status_code == 200
        person = Person(again, client, clock, first.id, job=first.job)
        job = person.current()
        if state == "asking":
            assert (job["state"], job["code"]) == ("failed", "interrupted")
            assert rows_of(again, "titles") == 0
            person.bring()  # and one can start again
        else:
            drain(again, clock)
            person.confirm(person.preview())
        assert len(person.titles()) == 2


def test_the_details_are_written_by_the_index_on_ref(
    app: FastAPI, first: Person, library: Steam, monkeypatch: pytest.MonkeyPatch
) -> None:
    # By the primary key, each of up to 20,000 updates would read every row of the job.
    database = app.state.database
    connect = database._connect
    ran: list[str] = []

    def traced() -> sqlite3.Connection:
        connection: sqlite3.Connection = connect()
        connection.set_trace_callback(ran.append)
        return connection

    monkeypatch.setattr(database, "_connect", traced)
    first.look()
    updates = [
        one for one in ran if one.startswith("UPDATE import_job_rows ") and "SET found" in one
    ]
    assert updates
    with database.read() as connection:
        for update in updates:
            plan = [row["detail"] for row in connection.execute(f"EXPLAIN QUERY PLAN {update}")]
            assert any("import_job_rows_ref (job_id=? AND ref=?)" in step for step in plan), plan


def test_10000_games_in_one_import(first: Person, steam: Steam, igdb: Catalogue) -> None:
    for number in range(1, 10_001):
        igdb.knows(number)
    steam.libraries[ACCOUNT] = listing(*(game(number, number % 3) for number in range(1, 10_001)))
    preview = first.look()
    assert preview["counts"]["new"] == 10_000
    result = first.confirm(preview)
    assert result["titles_added"] == 10_000
    assert result["backlog"] == 3_333
    assert rows_of(first.app, "playtimes") == 10_000
    assert rows_of(first.app, "title_search") == 10_000


def test_calls_for_1000_games(first: Person, steam: Steam, igdb: Catalogue) -> None:
    for number in range(1, 1001):
        igdb.knows(number)
    steam.libraries[ACCOUNT] = listing(*(game(number) for number in range(1, 1001)))
    first.account = CUSTOM
    first.bring()
    print(f"CALLS steam {len(steam.calls)} igdb {len(igdb.calls)}")
    assert (len(steam.calls), len(igdb.calls)) == (2, 11)


def test_the_key_and_the_account_are_nowhere(
    first: Person,
    library: Steam,
    settings: Settings,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    replies: list[str] = []
    first.client.event_hooks["response"] = [lambda r: replies.append(r.read().decode())]
    library.header_refused = True
    first.account = CUSTOM
    first.bring()
    first.account = f"https://steamcommunity.com/profiles/{ACCOUNT}"
    for status in (403, 429, 500):
        library.status = status
        first.start()
        drain(first.app, first.clock)
        replies.append(str(first.current()))
    library.status = 200
    library.libraries[ACCOUNT] = b'{"response": {"games": ['
    first.start()
    drain(first.app, first.clock)
    first.current()
    assert steam_module.STEAM.key in str(first.client.get("/api/v1/lookups").json())
    stored = b"".join(
        path.read_bytes() for path in settings.config_dir.rglob("*") if path.is_file()
    )
    for secret in (APP_KEY, ACCOUNT, CUSTOM):
        assert secret not in caplog.text, secret
        assert secret not in "".join(replies), secret
        assert secret.encode() not in stored, secret
