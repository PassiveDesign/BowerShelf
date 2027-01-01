"""App keys: what another program signs in with, and what it cannot reach."""

import io
import logging
import zipfile
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.config import Settings
from bowershelf.security import app_keys
from bowershelf.security.sessions import SignedInUser, token_hash
from tests.conftest import PASSPHRASE, Account, FakeClock, cheap_hasher, claim, make_client
from tests.records import add, record_body
from tests.test_wishlist import Other, other

__all__ = ["other"]

# Written out, not taken from the code: a route a key newly reaches has to be added here too.
REACHED = {
    ("GET", "/api/v1/app/games"),
    ("GET", "/api/v1/app/covers/{cover_id}"),
    ("GET", "/api/v1/app/people"),
    ("GET", "/api/v1/app/plays"),
    ("POST", "/api/v1/app/plays"),
    ("POST", "/api/v1/app/plays/batch"),
    ("PATCH", "/api/v1/app/plays/{play_id}"),
    ("DELETE", "/api/v1/app/plays/{play_id}"),
}
BOTH: tuple[app_keys.Permission, ...] = ("read", "record")


def bearing(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def key_for(
    app: FastAPI,
    user_id: str,
    permissions: Sequence[app_keys.Permission] = BOTH,
    name: str = "Tiebreaker",
) -> str:
    maker = SignedInUser(user_id, "first", "First", True, 1, "")
    with app.state.database.write() as connection:
        _, key = app_keys.make(connection, maker, name, permissions, app.state.clock.now())
    return key


def filled(path: str) -> str:
    """The path with a UUID for every parameter."""
    return "/".join(str(uuid4()) if part.startswith("{") else part for part in path.split("/"))


def routes(app: FastAPI) -> set[tuple[str, str]]:
    return {
        (method, context.path)
        for context in iter_route_contexts(app.routes)
        if context.path is not None
        for method in context.methods or ()
    }


def code(response: object) -> str:
    return str(response.json()["detail"]["code"])  # type: ignore[attr-defined]


@pytest.fixture
def built(tmp_path: Path, clock: FakeClock) -> FastAPI:
    """The application with a built web app, so that its pages are there to be refused."""
    web = tmp_path / "dist"
    (web / "assets").mkdir(parents=True)
    (web / "index.html").write_text("<title>BowerShelf</title>", "utf-8")
    (web / "assets" / "app-1.js").write_text("export {};", "utf-8")
    return create_app(
        Settings(config_dir=tmp_path / "config"),
        clock=clock,
        hasher=cheap_hasher(),
        web_dir=web,
        background=False,
    )


@pytest.fixture
def program(built: FastAPI) -> Iterator[tuple[TestClient, str]]:
    """A program: no cookie, and a key that may do everything a key may."""
    with make_client(built) as person:
        owner = claim(person, built)
    key = key_for(built, owner.user_id)
    with TestClient(built, headers=bearing(key)) as client:
        yield client, key


def test_every_route_is_closed_to_a_key_unless_opened(
    built: FastAPI, program: tuple[TestClient, str]
) -> None:
    client, _ = program
    reached = set()
    for method, path in sorted(routes(built)):
        response = client.request(method, filled(path))
        if response.status_code == 403 and method == "HEAD":
            continue  # a refusal of HEAD has no body to look in
        if response.status_code == 403 and code(response) == "not_for_keys":
            continue
        reached.add((method, path))
    assert reached == REACHED & routes(built)
    assert set(app_keys.OPEN) == REACHED


def test_the_walk_sees_every_route(built: FastAPI) -> None:
    walked = {path for _, path in routes(built)}
    assert set(built.openapi()["paths"]) <= walked
    assert "/api/openapi.json" in walked
    assert len(walked) > 60


def test_what_is_no_route_is_closed_too(program: tuple[TestClient, str]) -> None:
    client, _ = program
    for path in (
        "/",
        "/settings",
        "/assets/app-1.js",
        "/api/v1/nothing",
        "/api/v1/app/",
        "/api/v1/app/games/",
    ):
        response = client.get(path, headers={"Accept": "text/html"})
        assert (response.status_code, code(response)) == (403, "not_for_keys"), path
        assert response.headers["WWW-Authenticate"] == 'Bearer error="insufficient_scope"'
    assert client.head("/api/v1/app/games").status_code == 403
    assert code(client.options("/api/v1/app/games")) == "not_for_keys"


def test_a_new_route_is_closed(app: FastAPI) -> None:
    @app.get("/api/v1/app/new")
    @app.get("/api/v1/new")
    def new() -> str:
        return "reached"

    with make_client(app) as person:
        owner = claim(person, app)
        key = key_for(app, owner.user_id)
        assert person.get("/api/v1/app/new").json() == "reached"
    with TestClient(app, headers=bearing(key)) as client:
        for path in ("/api/v1/app/new", "/api/v1/new"):
            assert code(client.get(path)) == "not_for_keys", path


def test_the_open_routes_let_a_key_in(program: tuple[TestClient, str]) -> None:
    client, _ = program
    for method, path in sorted(REACHED):
        response = client.request(method, filled(path))
        if response.status_code in (401, 403):
            assert code(response) not in ("bad_key", "not_for_keys", "key_may_not"), path


def rows(app: FastAPI) -> list[int]:
    with app.state.database.read() as connection:
        return [
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
            for table in ("users", "sessions", "changes", "history", "plays")
        ]


def test_a_bad_key_is_nobody(client: TestClient, app: FastAPI, account: Account) -> None:
    good = key_for(app, account.user_id)
    revoked = key_for(app, account.user_id, name="Gone")
    with app.state.database.write() as connection:
        (_, gone) = app_keys.listing(connection)
        app_keys.revoke(connection, gone["id"])
    assert client.get("/api/v1/home").status_code == 200  # the session is alive
    before = rows(app)
    sent: list[list[tuple[str, str]]] = [
        [("Authorization", f"Bearer {app_keys.PREFIX}unknown")],
        [("Authorization", f"Bearer {revoked}")],
        [("Authorization", "Bearer")],
        [("Authorization", f"Bearer {good}"), ("Authorization", "Basic x")],
        [("Authorization", "bearer nothing")],
    ]
    for headers in sent:
        for method, path in (
            ("GET", "/api/v1/home"),
            ("POST", "/api/v1/session"),
            ("GET", "/api/v1/setup"),
            ("GET", "/api/health"),
        ):
            response = client.request(
                method,
                path,
                headers=headers,
                json={"username": "first", "password": PASSPHRASE} if method == "POST" else None,
            )
            assert (response.status_code, code(response)) == (401, "bad_key"), (headers, path)
            assert response.headers["WWW-Authenticate"] == 'Bearer error="invalid_token"'
            assert "set-cookie" not in response.headers
    assert rows(app) == before


def test_a_good_key_ignores_the_cookie(client: TestClient, app: FastAPI, account: Account) -> None:
    key = key_for(app, account.user_id)
    assert client.get("/api/v1/home").status_code == 200
    response = client.get("/api/v1/home", headers=bearing(key))
    assert (response.status_code, code(response)) == (403, "not_for_keys")
    small = client.get("/api/v1/home", headers={"Authorization": f"bearer {key}"})
    assert code(small) == "not_for_keys"


def test_other_schemes_change_nothing(
    client: TestClient, raw_client: TestClient, app: FastAPI, account: Account
) -> None:
    raw_client.cookies.set("bowershelf_session", client.cookies["bowershelf_session"])
    for value in ("Basic x", "", "Bearerx y"):
        headers = {"Authorization": value}
        assert raw_client.get("/api/v1/home", headers=headers).status_code == 200, value
        written = raw_client.post("/api/v1/locations", headers=headers, json={"name": "Shelf"})
        assert code(written) == "cross_site_blocked", value


def test_failed_keys_are_limited_by_address(
    app: FastAPI, client: TestClient, account: Account, clock: FakeClock
) -> None:
    good = bearing(key_for(app, account.user_id))
    bad = bearing("bowershelf_wrong")
    path = "/api/v1/app/people"
    with (
        TestClient(app, client=("192.0.2.1", 1)) as loud,
        TestClient(app, client=("192.0.2.2", 1)) as quiet,
    ):
        for _ in range(100):
            assert loud.get(path, headers=good).status_code not in (401, 429)
        for _ in range(app_keys.FAILURES):
            assert loud.get(path, headers=bad).status_code == 401
        for headers in (bad, good):
            response = loud.get(path, headers=headers)
            assert (response.status_code, code(response)) == (429, "too_many_attempts")
            assert response.headers["Retry-After"] == "900"
        assert quiet.get(path, headers=good).status_code not in (401, 429)
        signed = {"username": "first", "password": PASSPHRASE}
        answer = loud.post("/api/v1/session", json=signed, headers={"X-BowerShelf-CSRF": "x"})
        assert answer.status_code == 200, answer.text
        clock.advance(minutes=15, seconds=1)
        loud.cookies.clear()
        assert loud.get(path, headers=good).status_code not in (401, 429)


def test_last_used_is_written_once_a_minute(
    app: FastAPI, client: TestClient, account: Account, clock: FakeClock
) -> None:
    key = bearing(key_for(app, account.user_id))

    def last_used() -> str | None:
        with app.state.database.read() as connection:
            (item,) = app_keys.listing(connection)
        found: str | None = item["last_used_at"]
        return found

    def use(**later: float) -> str | None:
        clock.advance(**later)
        client.get("/api/v1/app/people", headers=key)
        return last_used()

    assert last_used() is None
    assert use() == "2026-01-01T12:00:00Z"
    assert use(seconds=59) == "2026-01-01T12:00:00Z"
    assert use(seconds=1) == "2026-01-01T12:01:00Z"


def new_key(
    client: TestClient, name: str = "Tiebreaker", status: int = 201, *permissions: str
) -> Any:
    body = {"name": name, "permissions": list(permissions or BOTH)}
    response = client.post("/api/v1/keys", json=body)
    assert response.status_code == status, response.text
    return response.json()


def keys_of(client: TestClient) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = client.get("/api/v1/keys").json()["items"]
    return found


def test_a_key_is_shown_once_and_only_its_hash_is_kept(
    client: TestClient, app: FastAPI, account: Account
) -> None:
    made = new_key(client, "  Tiebreaker ", 201, "record", "record")
    key = made.pop("key")
    assert key.startswith(app_keys.PREFIX) and len(key) > 40
    assert made == {
        "id": made["id"],
        "name": "Tiebreaker",
        "user_id": account.user_id,
        "permissions": ["record"],
        "created_at": "2026-01-01T12:00:00Z",
        "last_used_at": None,
    }
    assert keys_of(client) == [made]
    with app.state.database.read() as connection:
        (row,) = connection.execute("SELECT * FROM app_keys").fetchall()
    assert row["key_hash"] == token_hash(key)
    assert key not in [str(value) for value in tuple(row)]


def test_what_a_key_needs(client: TestClient, account: Account) -> None:
    for body in (
        {"name": "A", "permissions": []},
        {"name": "A", "permissions": ["write"]},
        {"name": "A", "permissions": ["read", "record", "read"]},
        {"name": " ", "permissions": ["read"]},
        {"name": "x" * 65, "permissions": ["read"]},
        {"name": "A"},
    ):
        assert client.post("/api/v1/keys", json=body).status_code == 422, body
    assert keys_of(client) == []


def test_a_name_is_taken_only_while_its_key_is_there(client: TestClient, account: Account) -> None:
    made = new_key(client)
    assert (
        code(client.post("/api/v1/keys", json={"name": "TIEBREAKER", "permissions": ["read"]}))
        == "name_taken"
    )
    assert client.delete(f"/api/v1/keys/{made['id']}").status_code == 204
    again = new_key(client, "TIEBREAKER")
    assert [item["id"] for item in keys_of(client)] == [again["id"]]


def test_who_may_revoke_and_at_once(
    client: TestClient, app: FastAPI, account: Account, other: Other
) -> None:
    first = new_key(client, "Mine")
    second = new_key(other.client, "Yours")
    assert [item["name"] for item in keys_of(other.client)] == ["Mine", "Yours"]
    refused = other.client.delete(f"/api/v1/keys/{first['id']}")
    assert (refused.status_code, code(refused)) == (403, "not_your_key")
    with TestClient(app) as program:
        bearer = bearing(second["key"])
        assert program.get("/api/v1/app/people", headers=bearer).status_code not in (401, 403)
        assert other.client.delete(f"/api/v1/keys/{second['id']}").status_code == 204
        gone = program.get("/api/v1/app/people", headers=bearer)
        assert (gone.status_code, code(gone)) == (401, "bad_key")
    third = new_key(other.client, "Again")
    assert client.delete(f"/api/v1/keys/{third['id']}").status_code == 204  # the first account
    assert code(client.delete(f"/api/v1/keys/{third['id']}")) == "not_found"
    assert [item["name"] for item in keys_of(client)] == ["Mine"]


def test_a_key_is_nowhere_in_readable_form(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    add(client, record_body("Board", category="board_game", details={}, barcodes=[]))
    key = new_key(client)["key"]
    with TestClient(app) as program:
        program.get("/api/v1/app/people", headers=bearing(key))
        program.get("/api/v1/home", headers=bearing(key))
        program.get("/api/v1/app/people", headers=bearing(key + "x"))
        program.get("/api/v1/app/people", headers=[("Authorization", f"Bearer {key}")] * 2)
    app.state.backups.take("asked")

    found = [caplog.text.encode()]
    files = [path for path in settings.config_dir.rglob("*") if path.is_file()]
    assert any("backups" in path.parts for path in files)
    found += [path.read_bytes() for path in files]
    archive = client.get("/api/v1/export/everything.zip")
    assert archive.status_code == 200
    with zipfile.ZipFile(io.BytesIO(archive.content)) as opened:
        exported = [opened.read(name) for name in opened.namelist()]
    exported.append(client.get("/api/v1/export/board_game.csv").content)
    exported.append(client.get("/api/v1/sync?limit=500").content)
    exported.append(client.get("/api/v1/keys").content)
    for content in found + exported:
        assert key.encode() not in content
    for content in exported:
        assert token_hash(key).encode() not in content
