import re
import socket
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from pathlib import Path

import argon2
import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.config import Settings
from bowershelf.security.csrf import HEADER
from bowershelf.security.sessions import COOKIE, csrf_token

PASSPHRASE = "correct horse battery staple"  # noqa: S105 - invented for tests


class FakeClock:
    def __init__(self) -> None:
        self.moment = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)

    def now(self) -> datetime:
        return self.moment

    def advance(self, **delta: float) -> None:
        self.moment += timedelta(**delta)


def cheap_hasher() -> argon2.PasswordHasher:
    return argon2.PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)


Answer = httpx2.Response | Callable[[httpx2.Request], httpx2.Response]


class FakeVendors(httpx2.MockTransport):
    """Stands for every vendor. A request nobody registered is a failed test."""

    def __init__(self) -> None:
        super().__init__(self._handle)
        self.calls: list[httpx2.Request] = []
        self._answers: dict[tuple[str, str, str], list[Answer]] = {}

    def register(self, method: str, host: str, path: str, *answers: Answer) -> None:
        """Answers are given in order, and the last one stays. ``path`` is as sent."""
        self._answers[(method, host, path)] = list(answers)

    def json(self, host: str, path: str, body: object, method: str = "GET") -> None:
        self.register(method, host, path, lambda request: httpx2.Response(200, json=body))

    def urls(self) -> list[str]:
        return [str(request.url) for request in self.calls]

    def _handle(self, request: httpx2.Request) -> httpx2.Response:
        self.calls.append(request)
        path = request.url.raw_path.decode().partition("?")[0]
        answers = self._answers.get((request.method, request.url.host, path))
        if not answers:
            raise AssertionError(f"No answer registered for {request.method} {request.url}")
        answer = answers.pop(0) if len(answers) > 1 else answers[0]
        if isinstance(answer, httpx2.Response):
            return httpx2.Response(
                answer.status_code, headers=answer.headers, content=answer.content
            )
        return answer(request)


_LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test reaches beyond this machine, even if the code swallows the error."""
    tried: list[str] = []
    resolve = socket.getaddrinfo
    connect = socket.socket.connect

    def guarded_resolve(host: object, *args: object, **kwargs: object) -> object:
        name = host.decode() if isinstance(host, bytes) else host
        if name is not None and name not in _LOOPBACK:
            tried.append(str(name))
            raise OSError("Tests may not use the network")
        return resolve(host, *args, **kwargs)  # type: ignore[arg-type]

    def guarded_connect(self: socket.socket, address: object) -> None:
        inet = self.family in (socket.AF_INET, socket.AF_INET6)
        if inet and isinstance(address, tuple) and address[0] not in _LOOPBACK:
            tried.append(str(address[0]))
            raise OSError("Tests may not use the network")
        connect(self, address)  # type: ignore[arg-type]

    monkeypatch.setattr(socket, "getaddrinfo", guarded_resolve)
    monkeypatch.setattr(socket.socket, "connect", guarded_connect)
    yield
    assert tried == [], "a test tried to use the network"


@pytest.fixture
def vendors() -> FakeVendors:
    return FakeVendors()


def setup_code(app: FastAPI) -> str:
    code = app.state.setup_code._code
    assert isinstance(code, str) and re.fullmatch(r"[0-9a-f]{16}", code)
    return code


def _add_csrf_header(request: httpx2.Request) -> None:
    """Do what the web app does: send the value bound to the current session."""
    if HEADER in request.headers:
        return
    cookies = SimpleCookie(request.headers.get("cookie", ""))
    session = cookies.get(COOKIE)
    request.headers[HEADER] = csrf_token(session.value) if session else "no-session"


def make_client(app: FastAPI, base_url: str = "http://testserver") -> TestClient:
    client = TestClient(app, base_url=base_url)
    client.event_hooks = {"request": [_add_csrf_header]}
    return client


@dataclass
class Account:
    user_id: str
    csrf: str


def claim(client: TestClient, app: FastAPI, username: str = "first") -> Account:
    """Create the first account and leave the client signed in."""
    response = client.post(
        "/api/v1/setup",
        json={
            "code": setup_code(app),
            "username": username,
            "display_name": username.title(),
            "password": PASSPHRASE,
        },
    )
    assert response.status_code == 201, response.text
    return Account(response.json()["user"]["id"], response.json()["csrf_token"])


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(config_dir=tmp_path)


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def app(settings: Settings, clock: FakeClock, vendors: FakeVendors) -> FastAPI:
    return create_app(
        settings,
        clock=clock,
        hasher=cheap_hasher(),
        transport=vendors,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        background=False,
    )


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with make_client(app) as test_client:
        yield test_client


@pytest.fixture
def raw_client(app: FastAPI) -> Iterator[TestClient]:
    """A client that adds nothing, for playing the attacker."""
    with TestClient(app, base_url="http://bowershelf.example.test") as test_client:
        yield test_client


@pytest.fixture
def account(client: TestClient, app: FastAPI) -> Account:
    return claim(client, app)
