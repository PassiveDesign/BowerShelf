"""App keys: how another program signs in, and everything it can reach.

Only the SHA-256 of a key is stored. A request that carries a key is decided here, before
routing: it passes only to what ``OPEN`` names, whatever the routes behind it declare.
"""

import secrets
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal, cast
from uuid import uuid4

from fastapi import Depends, HTTPException, Request
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import compile_path
from starlette.types import ASGIApp, Receive, Scope, Send

from bowershelf.clock import format_time
from bowershelf.db import Database
from bowershelf.errors import api_error
from bowershelf.security.ratelimit import SlidingWindowLimiter
from bowershelf.security.sessions import SignedInUser, token_hash

PREFIX = "bowershelf_"
SCOPE = "bowershelf.app_key"  # set here only; a client cannot
FAILURES = 30  # for each address, in the limiter's window
_USED_EVERY = timedelta(minutes=1)
Permission = Literal["read", "record"]

# Everything a key can reach. Whatever is not here is closed to it, new routes included.
OPEN: dict[tuple[str, str], Permission] = {
    ("GET", "/api/v1/app/games"): "read",
    ("GET", "/api/v1/app/covers/{cover_id}"): "read",
    ("GET", "/api/v1/app/people"): "read",
    ("GET", "/api/v1/app/plays"): "record",
    ("POST", "/api/v1/app/plays"): "record",
    ("POST", "/api/v1/app/plays/batch"): "record",
    ("PATCH", "/api/v1/app/plays/{play_id}"): "record",
    ("DELETE", "/api/v1/app/plays/{play_id}"): "record",
}
_OPEN = [(method, compile_path(path)[0], need) for (method, path), need in OPEN.items()]


@dataclass(frozen=True)
class AppKey:
    id: str
    name: str
    permissions: frozenset[Permission]
    maker: SignedInUser  # never an administrator: a key has no more than its own rights


def _public(row: sqlite3.Row) -> dict[str, Any]:
    permissions = [name for name in ("read", "record") if row[f"may_{name}"]]
    shown = ("id", "name", "user_id", "created_at", "last_used_at")
    return {**{column: row[column] for column in shown}, "permissions": permissions}


def make(
    connection: sqlite3.Connection,
    user: SignedInUser,
    name: str,
    permissions: Sequence[Permission],
    now: datetime,
) -> tuple[dict[str, Any], str]:
    """A new key, and its record. The key itself is nowhere after this."""
    key = PREFIX + secrets.token_urlsafe(32)
    key_id = str(uuid4())
    connection.execute(
        "INSERT INTO app_keys (id, name, key_hash, user_id, may_read, may_record, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            key_id,
            name,
            token_hash(key),
            user.id,
            "read" in permissions,
            "record" in permissions,
            format_time(now),
        ),
    )
    row = connection.execute("SELECT * FROM app_keys WHERE id = ?", (key_id,)).fetchone()
    return _public(row), key


def listing(connection: sqlite3.Connection) -> list[dict[str, Any]]:
    """Everybody's keys, the oldest first."""
    rows = connection.execute("SELECT * FROM app_keys ORDER BY created_at, rowid")
    return [_public(row) for row in rows]


def named(connection: sqlite3.Connection, name: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM app_keys WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    return row is not None


def owner_of(connection: sqlite3.Connection, key_id: str) -> str | None:
    row = connection.execute("SELECT user_id FROM app_keys WHERE id = ?", (key_id,)).fetchone()
    return None if row is None else str(row[0])


def revoke(connection: sqlite3.Connection, key_id: str) -> None:
    """The row goes. Its plays keep the app's name."""
    connection.execute("DELETE FROM app_keys WHERE id = ?", (key_id,))


def find(database: Database, key: str, now: datetime) -> AppKey | None:
    """The key that was sent, if there is one like it. Notes when it was last used."""
    with database.read() as connection:
        row = connection.execute(
            "SELECT k.id, k.name, k.may_read, k.may_record, k.last_used_at,"
            " u.id AS user_id, u.username, u.display_name, u.version"
            " FROM app_keys k JOIN users u ON u.id = k.user_id WHERE k.key_hash = ?",
            (token_hash(key),),
        ).fetchone()
    if row is None:
        return None
    # The stored form sorts as the times do.
    if row["last_used_at"] is None or row["last_used_at"] <= format_time(now - _USED_EVERY):
        with database.write() as connection:
            connection.execute(
                "UPDATE app_keys SET last_used_at = ? WHERE id = ?", (format_time(now), row["id"])
            )
    maker = SignedInUser(
        row["user_id"], row["username"], row["display_name"], False, row["version"], ""
    )
    permissions: frozenset[Permission] = frozenset(
        name for name in ("read", "record") if row[f"may_{name}"]
    )
    return AppKey(row["id"], row["name"], permissions, maker)


def bearer(headers: Iterable[tuple[bytes, bytes]]) -> str | None:
    """The key a program sent. None: no program. "": one that cannot be read."""
    sent = [
        value.decode("latin-1").split(None, 1)
        for name, value in headers
        if name == b"authorization"
    ]
    if not any(parts and parts[0].lower() == "bearer" for parts in sent):
        return None
    return sent[0][1].strip() if len(sent) == 1 and len(sent[0]) == 2 else ""


def _needs(method: str, path: str) -> Permission | None:
    for open_method, regex, need in _OPEN:
        if open_method == method and regex.fullmatch(path):
            return need
    return None


_INSUFFICIENT = {"WWW-Authenticate": 'Bearer error="insufficient_scope"'}


class KeyGate:
    """The one reader of ``Authorization``. A request with a key is decided here, and passes
    on without the key and without any cookie.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        key = bearer(scope["headers"]) if scope["type"] == "http" else None
        if key is None:
            await self.app(scope, receive, send)
            return
        try:
            admitted = await run_in_threadpool(self._admit, scope, key)
        except HTTPException as error:
            response = JSONResponse(
                {"detail": error.detail}, status_code=error.status_code, headers=error.headers
            )
            await response(scope, receive, send)
            return
        headers = [
            (name, value)
            for name, value in scope["headers"]
            if name not in (b"cookie", b"authorization")
        ]
        await self.app({**scope, "headers": headers, SCOPE: admitted}, receive, send)

    def _admit(self, scope: Scope, key: str) -> AppKey:
        state = scope["app"].state
        limiter: SlidingWindowLimiter = state.limiter
        client = scope.get("client")
        tries = ("app_key", client[0] if client else "unknown")
        wait = limiter.wait(tries, FAILURES)
        if wait is not None:
            raise api_error(
                429,
                "too_many_attempts",
                "Too many attempts. Try again later",
                headers={"Retry-After": str(wait)},
            )
        found = find(state.database, key, state.clock.now())
        if found is None:
            limiter.attempt([(tries, FAILURES)])
            raise api_error(
                401,
                "bad_key",
                "This app key is not valid",
                headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
            )
        need = _needs(scope["method"], scope["path"])
        if need is None:
            raise api_error(
                403, "not_for_keys", "An app key cannot be used here", headers=_INSUFFICIENT
            )
        if need not in found.permissions:
            raise api_error(
                403, "key_may_not", "This app key may not do that", headers=_INSUFFICIENT
            )
        return found


def app_key(request: Request) -> AppKey:
    found = request.scope.get(SCOPE)
    if found is None:
        # Not "not_signed_in", which would sign the web app out.
        raise api_error(
            401,
            "key_required",
            "Only a program with an app key can ask this",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return cast(AppKey, found)


KeyDep = Annotated[AppKey, Depends(app_key)]
