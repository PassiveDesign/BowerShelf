import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import argon2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.app import create_app
from bowershelf.config import Settings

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


def setup_code(app: FastAPI) -> str:
    code = app.state.setup_code._code
    assert isinstance(code, str) and re.fullmatch(r"[0-9a-f]{16}", code)
    return code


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
def app(settings: Settings, clock: FakeClock) -> FastAPI:
    return create_app(settings, clock=clock, hasher=cheap_hasher())


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture
def account(client: TestClient, app: FastAPI) -> Account:
    return claim(client, app)
