"""Versioned writes: every change to a record goes through here.

The caller owns the write transaction, so the read, the version check and the write
commit together.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from typing import Any
from uuid import UUID

from bowershelf import duplicates, memory, search, store
from bowershelf.categories.registry import Registry
from bowershelf.clock import format_time
from bowershelf.errors import api_error
from bowershelf.recorder import Action, record
from bowershelf.security.sessions import SignedInUser
from bowershelf.store import Kind, Record


def fresh(record_id: str, now: datetime) -> Record:
    """The fields every new record starts with."""
    stamp = format_time(now)
    return {
        "id": record_id,
        "version": 1,
        "created_at": stamp,
        "updated_at": stamp,
        "deleted_at": None,
    }


class Writer:
    """Writes by one person, at one moment, inside one transaction."""

    def __init__(
        self,
        connection: sqlite3.Connection,
        user: SignedInUser,
        now: datetime,
        registry: Registry,
        app: str | None = None,
    ) -> None:
        self.app = app
        self.connection = connection
        self.user = user
        self.now = now
        self.registry = registry
        # While set: the titles whose indexes wait, and whether the title itself changed.
        self._waiting: dict[str, bool] | None = None

    @contextmanager
    def indexing_once(self) -> Iterator[None]:
        """Index each title once, at the end, however often it is written meanwhile."""
        self._waiting = {}
        try:
            yield
            waiting, self._waiting = self._waiting, None
            for title_id, itself in waiting.items():
                if itself:
                    memory.remember(self.connection, self.registry, title_id)
                    duplicates.reindex(self.connection, self.registry, title_id)
                search.reindex(self.connection, self.registry, title_id)
        finally:
            self._waiting = None

    def fresh(self, record_id: str) -> Record:
        return fresh(record_id, self.now)

    def _index(self, kind: Kind, changed: Record) -> None:
        """Keep the search text and the barcode memory in step with what was just written."""
        if self._waiting is not None:
            if kind == "title":
                self._waiting[changed["id"]] = True
            elif kind in ("copy", "wishlist"):
                self._waiting.setdefault(changed["title_id"], False)
            return
        if kind == "title":
            memory.remember(self.connection, self.registry, changed["id"])
            duplicates.reindex(self.connection, self.registry, changed["id"])
            search.reindex(self.connection, self.registry, changed["id"])
        elif kind in ("copy", "wishlist"):
            search.reindex(self.connection, self.registry, changed["title_id"])

    def _record(
        self,
        kind: Kind,
        record_id: str,
        version: int,
        action: Action,
        before: Record | None,
        after: Record | None,
    ) -> None:
        seq = record(
            self.connection,
            actor_id=self.user.id,
            at=self.now,
            entity_type=kind,
            entity_id=record_id,
            version=version,
            action=action,
            before=before,
            after=after,
            app=self.app,
        )
        changed = after if after is not None else before
        assert changed is not None  # noqa: S101 - a write has one of the two
        self._follow(kind, action, changed, seq)

    def _follow(self, kind: Kind, action: Action, changed: Record, seq: int) -> None:
        """Note the titles whose change a program has to hear of."""
        if kind == "title":
            title_id = changed["id"]
        elif kind == "cover" or (kind == "copy" and action != "update"):
            title_id = changed["title_id"]
        else:
            return
        store.follow_title(self.connection, title_id, seq, owned=kind == "copy")

    def create(self, kind: Kind, new: Record) -> None:
        if store.get(self.connection, kind, new["id"]) is not None:
            raise api_error(409, "id_exists", "Something with this ID already exists")
        store.insert(self.connection, kind, new)
        self._record(kind, new["id"], new["version"], "create", None, new)
        self._index(kind, new)

    def current(self, kind: Kind, record_id: UUID, version: int, yours: dict[str, Any]) -> Record:
        """The record to change, refusing a stale version before anything else."""
        current = store.get(self.connection, kind, str(record_id))
        if current is None:
            raise api_error(404, "not_found", "There is no such record")
        if current["version"] != version:
            conflicts = []
            for name, value in yours.items():
                if name == "details" and isinstance(value, dict):
                    pairs = [
                        (f"details.{key}", current["details"].get(key), item)
                        for key, item in value.items()
                    ]
                else:
                    pairs = [(name, current.get(name), value)]
                conflicts += [
                    {"field": field, "current": theirs, "yours": mine}
                    for field, theirs, mine in pairs
                    if theirs != mine
                ]
            raise api_error(
                409,
                "stale_version",
                "Someone else changed this first",
                current=current,
                yours=yours,
                conflicts=conflicts,
            )
        if current["deleted_at"] is not None:
            raise api_error(404, "not_found", "There is no such record")
        return current

    def save(self, kind: Kind, before: Record, after: Record) -> Record:
        """Write a change. Nothing changed means no new version, feed item or history."""
        if after == before:
            return before
        after = {**after, "version": before["version"] + 1, "updated_at": format_time(self.now)}
        store.update(self.connection, kind, after)
        self._record(kind, after["id"], after["version"], "update", before, after)
        self._index(kind, after)
        return after

    def remove(self, kind: Kind, before: Record, deletion_id: str) -> None:
        """Mark as deleted. The row stays, under the id of this delete."""
        stamp = format_time(self.now)
        version = before["version"] + 1
        store.update(
            self.connection,
            kind,
            {**before, "version": version, "updated_at": stamp, "deleted_at": stamp},
        )
        store.set_deletion(self.connection, kind, before["id"], deletion_id)
        self._record(kind, before["id"], version, "delete", before, None)
        self._index(kind, before)

    def restore(self, kind: Kind, before: Record, changes: Record) -> Record:
        """Bring a deleted record back as a new version."""
        after = {
            **before,
            **changes,
            "version": before["version"] + 1,
            "updated_at": format_time(self.now),
            "deleted_at": None,
        }
        store.update(self.connection, kind, after)
        store.set_deletion(self.connection, kind, before["id"], None)
        self._record(kind, after["id"], after["version"], "restore", before, after)
        self._index(kind, after)
        return after
