"""Text that cannot be stored and bodies that are too big are refused before routing."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf.security.body import MAX_BYTES, MAX_DEPTH
from bowershelf.security.csrf import HEADER
from tests.conftest import PASSPHRASE, Account
from tests.records import add, copy, record_body

LONE = "\ud800"
JSON = {"Content-Type": "application/json"}
TABLES = ("changes", "history", "sessions", "users", "titles", "copies")


def counts(app: FastAPI) -> list[int]:
    with app.state.database.read() as connection:
        return [
            connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]  # noqa: S608
            for table in TABLES
        ]


def send(client: TestClient, method: str, path: str, body: bytes) -> Any:
    return client.request(method, path, content=body, headers=JSON)


def cases(title_id: str) -> Iterator[tuple[str, str, dict[str, Any]]]:
    """One body for each place a person can type, holding the marker."""
    marker = "MARK"
    titles = "/api/v1/titles"
    sign_in = "/api/v1/session"
    yield "POST", titles, record_body(marker)
    yield "POST", titles, record_body(details={"label": marker})
    yield "POST", titles, record_body(details={marker: "x"})
    yield "POST", titles, record_body(copies=[copy(notes=marker)])
    yield "POST", sign_in, {"username": marker, "password": PASSPHRASE}
    yield "POST", sign_in, {"username": "first", "password": marker}
    yield "PATCH", f"{titles}/{title_id}", {"version": 1, "changes": {marker: 1}}


@pytest.mark.parametrize("raw", [b"\\ud800", b"\xed\xa0\x80"], ids=["escaped", "raw"])
def test_a_lone_surrogate_is_refused_everywhere(
    client: TestClient, app: FastAPI, account: Account, raw: bytes
) -> None:
    title = add(client, record_body())
    before = counts(app)
    for method, path, body in cases(title["id"]):
        content = json.dumps(body).encode().replace(b"MARK", b"a" + raw + b"b")
        response = send(client, method, path, content)
        assert response.status_code == 422, (path, content)
        assert response.json()["detail"]["code"] == "bad_text", (path, content)
        assert LONE not in response.text
    assert counts(app) == before


def test_a_valid_pair_is_kept(client: TestClient, account: Account) -> None:
    name = "Smile \U0001f600"
    content = json.dumps(record_body(name)).encode()
    assert b"\\ud83d\\ude00" in content
    response = send(client, "POST", "/api/v1/titles", content)
    assert response.status_code == 201, response.text
    assert client.get(f"/api/v1/titles/{response.json()['id']}").json()["name"] == name


@pytest.mark.parametrize(
    ("content", "code"),
    [
        (b'{"name": NaN}', "bad_json"),
        (b'{"name": Infinity}', "bad_json"),
        (b'{"name": -Infinity}', "bad_json"),
        (b'{"name": 1e999}', "bad_text"),
        (b"[" * 100_000 + b"]" * 100_000, "bad_json"),
        (b'{"name": ', "bad_json"),
        (b'{"name": "\xff"}', "bad_json"),
    ],
    ids=["nan", "infinity", "minus-infinity", "too-big", "deep", "broken", "not-utf8"],
)
def test_bad_json_is_refused(
    client: TestClient, app: FastAPI, account: Account, content: bytes, code: str
) -> None:
    before = counts(app)
    response = send(client, "POST", "/api/v1/titles", content)
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == code
    assert counts(app) == before


@pytest.mark.parametrize("announced", [True, False], ids=["with-length", "without-length"])
def test_one_byte_too_many_is_refused(
    client: TestClient, app: FastAPI, monkeypatch: pytest.MonkeyPatch, announced: bool
) -> None:
    def never(*_: object) -> None:
        raise AssertionError("the password hasher was called")

    monkeypatch.setattr(app.state.passwords, "verify", never)
    monkeypatch.setattr(app.state.passwords, "hash", never)
    content = b" " * (MAX_BYTES + 1)
    response = client.post(
        "/api/v1/session", content=content if announced else iter([content]), headers=JSON
    )
    assert ("content-length" in response.request.headers) is announced
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "too_large"


def test_the_limit_itself_is_allowed(client: TestClient, account: Account) -> None:
    body = json.dumps({"username": "first", "password": PASSPHRASE}).encode()
    response = send(client, "POST", "/api/v1/session", body.ljust(MAX_BYTES))
    assert response.status_code == 200, response.text


def test_a_cross_site_request_is_refused_before_its_body(raw_client: TestClient) -> None:
    response = raw_client.post(
        "/api/v1/session",
        content=b" " * (MAX_BYTES * 2),
        headers={**JSON, HEADER: "1", "Origin": "https://evil.example.test"},
    )
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "cross_site_blocked"


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig", "utf-16", "utf-32-le"])
def test_nesting_is_bounded_before_parsing(
    client: TestClient, account: Account, encoding: str
) -> None:
    # The quote and brackets inside the string do not count.
    text = r'["\"[[[", ' + "[" * (MAX_DEPTH - 1) + "]" * MAX_DEPTH
    response = send(client, "POST", "/api/v1/titles", text.encode(encoding))
    assert response.status_code == 422
    assert not isinstance(response.json()["detail"], dict)  # parsed, then refused by shape
    deeper = ("[" * (MAX_DEPTH + 1) + "]" * (MAX_DEPTH + 1)).encode(encoding)
    refused = send(client, "POST", "/api/v1/titles", deeper)
    assert refused.json()["detail"]["code"] == "bad_json"


@pytest.mark.parametrize("end", ["", "\\"], ids=["unclosed", "lone-backslash"])
def test_a_body_of_quotes_is_refused_quickly(
    client: TestClient, account: Account, end: str
) -> None:
    content = ('"' + '\\"' * 400_000 + end).encode()
    response = send(client, "POST", "/api/v1/titles", content)
    assert response.json()["detail"]["code"] == "bad_json"
