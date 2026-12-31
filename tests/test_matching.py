"""Looking up later what came in without details. Everything here is invented."""

from typing import Any

from fastapi import FastAPI

from tests.conftest import FakeClock
from tests.records import add, copy
from tests.steam_fake import ACCOUNT, Catalogue, Steam, game, listing
from tests.test_steam_import import PC, Person, first, igdb, rows_of, settings, steam

__all__ = ["first", "igdb", "settings", "steam"]

DAY = 24 * 60 * 60


def jobs(app: FastAPI) -> list[tuple[str, str]]:
    with app.state.database.read() as connection:
        rows = connection.execute("SELECT ref, state FROM match_jobs ORDER BY ref").fetchall()
    return [(row["ref"], row["state"]) for row in rows]


def brought(first: Person, steam: Steam, igdb: Catalogue, *numbers: int) -> None:
    """Games brought in while IGDB is away."""
    steam.libraries[ACCOUNT] = listing(*(game(number) for number in numbers))
    igdb.status = 500
    first.bring()
    igdb.status = 200


def run(app: FastAPI, clock: FakeClock, seconds: int, step: int = 30) -> None:
    """The worker's loop, on a clock of its own."""
    until = clock.now().timestamp() + seconds
    while clock.now().timestamp() < until:
        if not app.state.matching.step():
            clock.advance(seconds=step)


def test_igdb_down_for_three_days(
    first: Person, steam: Steam, igdb: Catalogue, clock: FakeClock
) -> None:
    numbers = range(1, 451)
    for number in numbers:
        igdb.knows(number)
    brought(first, steam, igdb, *numbers)
    assert len(jobs(first.app)) == 450
    igdb.status = 500
    before = len(igdb.calls)
    run(first.app, clock, 3 * DAY, step=60)
    away = len(igdb.calls) - before
    # 1, 5, 30, 120 and 360 minutes, then every six hours.
    assert 10 <= away <= 20, away
    assert len(jobs(first.app)) == 450
    igdb.status = 200
    run(first.app, clock, DAY // 2, step=60)
    print(f"OUTAGE igdb 3 days, calls {away}")
    assert jobs(first.app) == []
    title = first.title("Invented Game 7")
    assert (title["details"]["igdb_id"], title["year"]) == (1007, 2015)
    assert title["details"]["steam_id"] == 7
    assert title["details"]["developer"] == "Studio One"


def test_what_was_typed_is_kept(
    first: Person, steam: Steam, igdb: Catalogue, clock: FakeClock
) -> None:
    igdb.knows(1)
    brought(first, steam, igdb, 1)
    title = first.title("Invented Game 1")
    changes: dict[str, Any] = {"details": {"developer": "My Studio"}, "year": 1999}
    edited = first.client.patch(
        f"/api/v1/titles/{title['id']}", json={"version": title["version"], "changes": changes}
    )
    assert edited.status_code == 200, edited.text
    assert first.app.state.matching.step()
    after = first.client.get(f"/api/v1/titles/{title['id']}").json()
    assert (after["name"], after["year"]) == ("Invented Game 1", 1999)
    assert after["details"]["developer"] == "My Studio"
    assert after["details"]["igdb_id"] == 1001


def test_a_title_matched_by_hand_is_done_with(first: Person, steam: Steam, igdb: Catalogue) -> None:
    igdb.knows(1)
    brought(first, steam, igdb, 1)
    title = first.title("Invented Game 1")
    first.client.patch(
        f"/api/v1/titles/{title['id']}",
        json={"version": title["version"], "changes": {"details": {"igdb_id": 5}}},
    )
    assert first.app.state.matching.step()
    assert jobs(first.app) == []
    assert first.title("Invented Game 1")["details"]["igdb_id"] == 5


def test_a_second_title_is_flagged_not_merged(first: Person, steam: Steam, igdb: Catalogue) -> None:
    igdb.knows(1)
    body = {
        "category": "video_game",
        "name": "Already Here",
        "details": {"platform": PC, "igdb_id": 1001},
        "copies": [copy()],
    }
    add(first.client, body)
    brought(first, steam, igdb, 1)
    assert first.app.state.matching.step()
    assert len(first.titles()) == 2
    assert rows_of(first.app, "duplicates") == 1


def test_several_waits_for_a_person(
    first: Person, steam: Steam, igdb: Catalogue, clock: FakeClock
) -> None:
    igdb.knows(1, 11, 12)
    brought(first, steam, igdb, 1)
    assert first.app.state.matching.step()
    assert jobs(first.app) == [("1", "several")]
    assert not first.app.state.matching.step()
    assert "igdb_id" not in first.title("Invented Game 1")["details"]


def test_what_igdb_does_not_know_is_asked_about_after_thirty_days(
    first: Person, steam: Steam, igdb: Catalogue, clock: FakeClock
) -> None:
    steam.libraries[ACCOUNT] = listing(game(1))
    first.bring()
    assert jobs(first.app) == [("1", "unknown")]
    assert not first.app.state.matching.step()
    igdb.knows(1)
    clock.advance(days=31)
    assert first.app.state.matching.step()
    assert jobs(first.app) == []


def test_a_deleted_title_waits(first: Person, steam: Steam, igdb: Catalogue) -> None:
    igdb.knows(1)
    brought(first, steam, igdb, 1)
    title = first.title("Invented Game 1")
    path = f"/api/v1/titles/{title['id']}?version={title['version']}"
    assert first.client.delete(path).status_code == 204
    assert not first.app.state.matching.step()
    assert len(jobs(first.app)) == 1
