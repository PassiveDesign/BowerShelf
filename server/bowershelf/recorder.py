"""The one place that records a write in the change feed and the history.

Both rows go on the caller's connection, so they commit with the data or not at all.
"""

import json
import sqlite3
from collections.abc import Mapping
from datetime import datetime
from typing import Any, Literal, get_args

from bowershelf.clock import format_time

EntityType = Literal[
    "user",
    "location",
    "title",
    "copy",
    "photo",
    "wishlist",
    "cover",
    "scan",
    "duplicate",
    "play",
    "rating",
    "status",
    "playtime",
]
Action = Literal["create", "update", "delete", "restore"]

ENTITY_TYPES: frozenset[str] = frozenset(get_args(EntityType))
_SECRET_KEYS = frozenset({"password", "password_hash", "token_hash", "key_hash"})


def _refuse_secrets(value: object) -> None:
    if isinstance(value, Mapping):
        secret = _SECRET_KEYS.intersection(value)
        if secret:
            raise ValueError(f"Refusing to record {', '.join(sorted(secret))}")
        for item in value.values():
            _refuse_secrets(item)
    elif isinstance(value, list | tuple):
        for item in value:
            _refuse_secrets(item)


def _flatten(record: Mapping[str, Any] | None) -> dict[str, Any]:
    flat: dict[str, Any] = {}
    for name, value in (record or {}).items():
        if name == "details" and isinstance(value, Mapping):
            flat.update({f"details.{key}": item for key, item in value.items()})
        else:
            flat[name] = value
    return flat


def changed_fields(
    before: Mapping[str, Any] | None, after: Mapping[str, Any] | None
) -> dict[str, dict[str, Any]]:
    old, new = _flatten(before), _flatten(after)
    return {
        name: {"old": old.get(name), "new": new.get(name)}
        for name in {**old, **new}
        if old.get(name) != new.get(name)
    }


def record(
    connection: sqlite3.Connection,
    *,
    actor_id: str,
    at: datetime,
    entity_type: EntityType,
    entity_id: str,
    version: int,
    action: Action,
    before: Mapping[str, Any] | None,
    after: Mapping[str, Any] | None,
    app: str | None = None,
) -> int:
    """Write one feed item and one history row. ``before`` and ``after`` are public forms.
    ``app`` is the program that wrote, if a program did. Returns the feed item's number.
    """
    if entity_type not in ENTITY_TYPES:
        raise ValueError(f"Unknown entity type: {entity_type}")
    _refuse_secrets(before)
    _refuse_secrets(after)
    deleted = action == "delete"
    item = connection.execute(
        "INSERT INTO changes (entity_type, entity_id, op, version, data) VALUES (?, ?, ?, ?, ?)",
        (
            entity_type,
            entity_id,
            "delete" if deleted else "upsert",
            version,
            None if deleted else json.dumps(after, ensure_ascii=False),
        ),
    )
    connection.execute(
        "INSERT INTO history (at, user_id, entity_type, entity_id, version, action, fields, app)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            format_time(at),
            actor_id,
            entity_type,
            entity_id,
            version,
            action,
            json.dumps(changed_fields(before, after), ensure_ascii=False),
            app,
        ),
    )
    assert item.lastrowid is not None  # noqa: S101 - an insert has one
    return item.lastrowid
