"""Asking Steam. Invented replies in the documented shape, and no network."""

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.categories.video_game import steam
from bowershelf.config import Settings
from bowershelf.lookups.contract import (
    Busy,
    Hidden,
    LookupProblem,
    NoAccount,
    Refused,
    Unreachable,
    Unreadable,
)
from tests.conftest import Account, FakeClock, FakeVendors, claim, make_client
from tests.steam_fake import ACCOUNT, APP_KEY, CUSTOM, Steam, game, listing


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path, lookup_keys={steam.KEY: APP_KEY})


@pytest.fixture
def fake(vendors: FakeVendors) -> Steam:
    return Steam(vendors)


def collected(app: FastAPI, account: str = ACCOUNT) -> Any:
    return steam.join({"games": steam.ask(app.state.lookups, account, "games")})


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (ACCOUNT, ("id", ACCOUNT)),
        (f" {ACCOUNT} ", ("id", ACCOUNT)),
        (f"https://steamcommunity.com/profiles/{ACCOUNT}/", ("id", ACCOUNT)),
        (f"steamcommunity.com/profiles/{ACCOUNT}?l=english", ("id", ACCOUNT)),
        (f"https://www.steamcommunity.com/id/{CUSTOM}", ("name", CUSTOM)),
        (CUSTOM, ("name", CUSTOM)),
    ],
)
def test_each_way_of_naming_an_account(text: str, expected: tuple[str, str]) -> None:
    assert steam.account_of(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "two words",
        "https://example.test/id/name",
        "https://steamcommunity.com/profiles/123",
        "n" * 65,
        "a/b",
        "",
    ],
)
def test_what_is_no_account(text: str) -> None:
    with pytest.raises(NoAccount):
        steam.account_of(text)


def test_a_custom_name_is_resolved_and_an_unknown_one_is_said(app: FastAPI, fake: Steam) -> None:
    assert [row.name for row in collected(app, CUSTOM).rows] == [
        "Invented Game 10",
        "Invented Game 20",
    ]
    with pytest.raises(NoAccount):
        collected(app, "nobody-at-all")


def test_all_owned_games_are_asked_for_with_the_key_in_a_header(app: FastAPI, fake: Steam) -> None:
    collected(app)
    [call] = fake.calls
    assert dict(call.url.params) == {
        "steamid": ACCOUNT,
        "include_appinfo": "true",
        "include_played_free_games": "true",
        "skip_unvetted_apps": "false",
    }
    assert call.headers["x-webapi-key"] == APP_KEY


@pytest.mark.parametrize(
    "reply",
    [{"response": {}}, {"response": {"game_count": 0}}, listing()],
    ids=["hidden", "zero", "empty"],
)
def test_an_empty_reply_never_means_that_nothing_is_owned(
    app: FastAPI, fake: Steam, reply: Any
) -> None:
    fake.libraries[ACCOUNT] = reply
    with pytest.raises(Hidden):
        collected(app)


def test_a_short_reply_is_said_and_absence_says_nothing(app: FastAPI, fake: Steam) -> None:
    fake.libraries[ACCOUNT] = listing(game(10), count=3)
    found = collected(app)
    assert found.doubtful == ("",)
    assert found.notes == (
        "Steam says there are 3 games and listed 1. Some are missing from this list",
    )


def test_a_count_of_zero_with_games_still_has_the_games(app: FastAPI, fake: Steam) -> None:
    fake.libraries[ACCOUNT] = listing(game(10), count=0)
    found = collected(app)
    assert (len(found.rows), found.notes, found.doubtful) == (1, (), ())


def test_missing_and_odd_fields(app: FastAPI, fake: Steam, clock: FakeClock) -> None:
    later = int(clock.now().timestamp()) + 3 * 86_400
    fake.libraries[ACCOUNT] = listing(
        {"appid": 1},
        game(2, 30),
        game(3, 30, 0),
        game(4, 30, later),
        game(5, None, 1_600_000_000),
        {"name": "No number"},
        "nonsense",
        game(2, 99),
    )
    found = collected(app)
    assert [(row.line, row.name, row.minutes, row.last_played) for row in found.rows] == [
        (1, "Steam app 1", None, None),
        (2, "Invented Game 2", 30, None),
        (3, "Invented Game 3", 30, None),
        (4, "Invented Game 4", 30, None),
        (5, "Invented Game 5", None, 1_600_000_000),
    ]
    assert found.notes == ("2 of Steam's entries could not be read",)
    assert found.doubtful == ("",)


def test_10000_games_are_read(app: FastAPI, fake: Steam) -> None:
    fake.libraries[ACCOUNT] = listing(*(game(number, number) for number in range(1, 10_001)))
    assert len(collected(app).rows) == 10_000


@pytest.mark.parametrize(
    "reply",
    [b'{"response": {"game_count": 2, "games": [{"appid"', b"[]", b'{"response": 5}'],
    ids=["cut", "a list", "no object"],
)
def test_a_reply_that_cannot_be_read(app: FastAPI, fake: Steam, reply: bytes) -> None:
    fake.libraries[ACCOUNT] = reply
    with pytest.raises(LookupProblem) as raised:
        collected(app)
    assert not isinstance(raised.value, Hidden | NoAccount)


def test_a_key_refused_in_the_header_is_tried_in_the_address_and_remembered(
    app: FastAPI, fake: Steam
) -> None:
    fake.header_refused = True
    collected(app)
    collected(app)
    assert ["key" in call.url.params for call in fake.calls] == [False, True, True]


def test_a_refused_key_costs_two_calls(app: FastAPI, fake: Steam) -> None:
    fake.status = 403
    with pytest.raises(Refused):
        collected(app)
    assert len(fake.calls) == 2


@pytest.mark.parametrize(("status", "expected"), [(429, Busy), (500, Unreachable)])
def test_busy_and_away(
    app: FastAPI, fake: Steam, status: int, expected: type[LookupProblem]
) -> None:
    fake.status = status
    with pytest.raises(expected):
        collected(app)
    assert len(fake.calls) == 1


@pytest.fixture
def signed_in(app: FastAPI) -> Iterator[tuple[TestClient, Account]]:
    with make_client(app) as client:
        yield client, claim(client, app)


def test_the_key_is_checked_with_a_made_up_name(
    signed_in: tuple[TestClient, Account], fake: Steam
) -> None:
    client = signed_in[0]
    listed = client.get("/api/v1/lookups").json()
    assert "steam" in str(listed)
    reply = client.post("/api/v1/lookups/steam/check")
    assert reply.status_code == 200, reply.text
    assert [call.url.params["vanityurl"] for call in fake.calls] == ["bowershelf-check"]
    assert APP_KEY not in reply.text + str(listed)


def test_an_address_and_a_header_are_never_logged(
    app: FastAPI, fake: Steam, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    fake.header_refused = True
    collected(app)
    fake.status = 500
    with pytest.raises(Unreachable) as raised:
        collected(app)
    for word in (APP_KEY, ACCOUNT, HOST_WORD):
        assert word not in caplog.text
        assert word not in str(raised.value)
    assert isinstance(raised.value, Unreachable | Unreadable)


HOST_WORD = "api.steampowered.com"
