"""The deployer's check calls each configured service once and shows no secret."""

import httpx2
import pytest

from scripts.live_check import main
from tests.conftest import FakeVendors
from tests.test_covers import jpeg

KEY = "BOWERSHELF_DISCOGS_TOKEN"
ENV = {
    KEY: "invented-key",
    "BOWERSHELF_IGDB_CLIENT_ID": "invented-id",
    "BOWERSHELF_IGDB_CLIENT_SECRET": "invented-key",
    "BOWERSHELF_BGG_TOKEN": "invented-key",
    "BOWERSHELF_CONTACT_EMAIL": "owner@example.test",
}
PROBES = {
    "api.discogs.com": "/database/search",
    "musicbrainz.org": "/ws/2/url",
    "coverartarchive.org": "/release/76df3287-6cda-33eb-8e9a-044b5e15ffdd/front-250",
    "api.scryfall.com": "/cards/isd/51",
    "openlibrary.org": "/query.json",
    "api.upcitemdb.com": "/prod/trial/lookup",
    "id.twitch.tv": "/oauth2/token",
    "api.igdb.com": "/v4/games",
    "boardgamegeek.com": "/xmlapi2/thing",
}


def answer_all(vendors: FakeVendors, answer: httpx2.Response | None = None) -> None:
    for host, path in PROBES.items():
        method = "POST" if host in _POSTED else "GET"
        ok = (
            httpx2.Response(200, content=b"<items/>")
            if host == "boardgamegeek.com"
            else httpx2.Response(200, json=_reply(host))
        )
        vendors.register(method, host, path, answer or ok)


_POSTED = ("id.twitch.tv", "api.igdb.com")


def _reply(host: str) -> object:
    if host == "id.twitch.tv":
        return {"access_token": "invented-token", "expires_in": 3600}
    return [] if host == "api.igdb.com" else {}


def run(vendors: FakeVendors, env: dict[str, str]) -> int:
    return main(env, vendors, sleep=lambda seconds: None)


def test_each_configured_provider_is_called_once(
    vendors: FakeVendors, capsys: pytest.CaptureFixture[str]
) -> None:
    answer_all(vendors)
    assert run(vendors, ENV) == 0
    assert sorted(capsys.readouterr().out.splitlines()) == [
        "PASS BoardGameGeek",
        "PASS Cover Art Archive",
        "PASS Discogs",
        "PASS IGDB",
        "PASS MusicBrainz",
        "PASS Open Library",
        "PASS Scryfall",
        "PASS UPCitemdb",
        "SKIP BoardGameGeek covers: BOWERSHELF_STORE_COVERS does not name bgg",
        "SKIP Open Library covers: BOWERSHELF_STORE_COVERS does not name openlibrary",
        "SKIP Steam: BOWERSHELF_STEAM_API_KEY is not set",
    ]
    assert sorted(call.url.host for call in vendors.calls) == sorted(PROBES)

    vendors.calls.clear()
    assert run(vendors, {}) == 0
    assert f"SKIP Discogs: {KEY} is not set" in capsys.readouterr().out.splitlines()
    asked = [call.url.host for call in vendors.calls]
    assert "api.discogs.com" not in asked and "id.twitch.tv" not in asked
    assert "boardgamegeek.com" not in asked
    assert len(vendors.calls) == 5


def timeout(request: httpx2.Request) -> httpx2.Response:
    raise httpx2.ReadTimeout(f"timed out: {request.headers.get('authorization')} invented-key")


@pytest.mark.parametrize(
    ("answer", "exit_code", "reason"),
    [
        (httpx2.Response(200, json={}), 0, ""),
        (httpx2.Response(401), 1, "refused"),
        (httpx2.Response(429), 1, "busy"),
        (httpx2.Response(500, text="invented-key"), 1, "failed"),
        (httpx2.Response(404), 1, "not found"),
        (timeout, 1, "failed"),
    ],
)
def test_the_output_holds_no_secret(
    vendors: FakeVendors,
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    answer: object,
    exit_code: int,
    reason: str,
) -> None:
    answer_all(vendors)
    vendors.register("GET", "api.discogs.com", "/database/search", answer)  # type: ignore[arg-type]
    assert run(vendors, ENV) == exit_code
    output = capsys.readouterr()
    everything = output.out + output.err + caplog.text
    assert "invented-key" not in everything
    assert "owner@example.test" not in everything
    assert "https://" not in output.out + output.err
    wanted = f"FAIL Discogs: {reason}" if reason else "PASS Discogs"
    assert wanted in output.out.splitlines()
    assert "PASS Scryfall" in output.out.splitlines()


GEEKDO = "cf.geekdo-images.com"
COVER = "/b/id/240727-L.jpg"


def covers_answer(vendors: FakeVendors, content: bytes) -> None:
    answer_all(vendors)
    thing = f"<items><item id='13'><image>https://{GEEKDO}/a.jpg</image></item></items>"
    vendors.register(
        "GET", "boardgamegeek.com", "/xmlapi2/thing", httpx2.Response(200, content=thing.encode())
    )
    picture = httpx2.Response(200, content=content)
    vendors.register("GET", GEEKDO, "/a.jpg", picture)
    vendors.register("GET", "covers.openlibrary.org", COVER, picture)


@pytest.mark.parametrize(
    ("content", "exit_code", "result"),
    [(jpeg(), 0, "PASS {} covers"), (b"not a picture", 1, "FAIL {} covers: failed")],
    ids=["a picture", "broken"],
)
def test_one_cover_of_each_service_when_switched_on(
    vendors: FakeVendors,
    capsys: pytest.CaptureFixture[str],
    content: bytes,
    exit_code: int,
    result: str,
) -> None:
    covers_answer(vendors, content)
    env = {**ENV, "BOWERSHELF_STORE_COVERS": "openlibrary,bgg"}
    assert run(vendors, env) == exit_code
    lines = capsys.readouterr().out.splitlines()
    for label in ("BoardGameGeek", "Open Library"):
        assert result.format(label) in lines
    asked = [call.url.host for call in vendors.calls]
    assert asked.count(GEEKDO) == asked.count("covers.openlibrary.org") == 1


def test_a_cover_without_its_key_is_skipped(
    vendors: FakeVendors, capsys: pytest.CaptureFixture[str]
) -> None:
    covers_answer(vendors, jpeg())
    assert run(vendors, {"BOWERSHELF_STORE_COVERS": "bgg"}) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "SKIP BoardGameGeek covers: BOWERSHELF_BGG_TOKEN is not set" in lines
    assert GEEKDO not in [call.url.host for call in vendors.calls]


def test_unusable_settings(vendors: FakeVendors, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(vendors, {KEY: "two words"}) == 2
    output = capsys.readouterr()
    assert output.out == "" and KEY in output.err and "two words" not in output.err
    assert vendors.calls == []
