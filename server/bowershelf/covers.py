"""A title's cover from a vendor: asked for in a queue, fetched by one worker, kept on disk.

A cover is its own record, so a title's version does not move when its picture arrives
and the first edit after adding is not refused as stale.
"""

import json
import logging
import os
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from bowershelf import migrate, restore, running, store
from bowershelf.categories.contract import Category
from bowershelf.categories.registry import MODULES, Registry, load_registry
from bowershelf.clock import Clock, format_time
from bowershelf.db import Database
from bowershelf.lookups.contract import (
    Access,
    Busy,
    CoverPicture,
    CoverRef,
    Failed,
    LookupProblem,
    NotConfigured,
    NotFound,
    Refused,
    Unreadable,
)
from bowershelf.photos import PhotoStore, Processed, process
from bowershelf.security.sessions import SignedInUser
from bowershelf.store import Record
from bowershelf.writer import Writer

logger = logging.getLogger("bowershelf")

FORMATS = ("JPEG", "PNG", "WEBP")
# Minutes to wait after each failure. The sixth gives up.
_WAITS = (1, 5, 30, 120, 360)
_TIDY_EVERY_SECONDS = 60
_REST_SECONDS = 60  # a service that cannot be reached
_NO_KEY_REST_SECONDS = 3600  # nothing to ask with


def _key(reference: CoverRef | None) -> str | None:
    return None if reference is None else f"{reference.source.key}:{reference.ref}"


def _from_details(category: Category, details: dict[str, Any]) -> CoverRef | None:
    return None if category.cover is None else category.cover(details)


def reference(registry: Registry, title: Record | None) -> CoverRef | None:
    """Where a live title's cover comes from."""
    if title is None or title["deleted_at"] is not None:
        return None
    category = registry.get(title["category"])
    if category is None or not category.stores_covers:
        return None
    return _from_details(category, title["details"])


def queue(connection: sqlite3.Connection, title_id: str, user_id: str, now: int) -> None:
    """Ask for a title's cover, starting again if it was asked for before."""
    connection.execute(
        "INSERT OR REPLACE INTO cover_jobs"
        " (title_id, user_id, state, attempts, created_at, next_at)"
        " VALUES (?, ?, 'waiting', 0, ?, ?)",
        (title_id, user_id, now, now),
    )


def forget(connection: sqlite3.Connection, title_id: str) -> None:
    connection.execute("DELETE FROM cover_jobs WHERE title_id = ?", (title_id,))


def refused(connection: sqlite3.Connection, title_id: str) -> str | None:
    """The service whose cover of this title somebody removed."""
    row = connection.execute(
        "SELECT source FROM cover_refusals WHERE title_id = ?", (title_id,)
    ).fetchone()
    return None if row is None else str(row[0])


def allow(connection: sqlite3.Connection, title_id: str) -> None:
    connection.execute("DELETE FROM cover_refusals WHERE title_id = ?", (title_id,))


def remove_by_hand(writer: Writer, cover: Record) -> None:
    """A person says a cover is wrong. It goes, and is not fetched again unless asked for."""
    connection = writer.connection
    writer.remove("cover", cover, uuid4().hex)
    forget(connection, cover["title_id"])
    connection.execute(
        "INSERT OR REPLACE INTO cover_refusals (title_id, source, user_id, at) VALUES (?, ?, ?, ?)",
        (
            cover["title_id"],
            cover["source"].removesuffix(store.ALBUM),
            writer.user.id,
            format_time(writer.now),
        ),
    )


class NotNow(Exception):
    """Covers cannot be removed as things are. The message says why."""


def remove_all(config_dir: Path, word: str, clock: Clock) -> int:
    """Remove every stored cover of one service, with the server stopped. How many showed."""
    database_path = config_dir / "bowershelf.db"
    if not database_path.is_file():
        raise NotNow("There is no database there")
    try:
        held = running.hold(config_dir)
    except running.InUse:
        raise NotNow("BowerShelf is running, or a restore is. Stop it first") from None
    try:
        if restore.unfinished(config_dir):
            raise NotNow("A restore was not finished. Run it again")
        if migrate.pending(database_path) is not None:
            raise NotNow("Start this version of BowerShelf once first")
        removed, ids = _remove_records(Database(database_path), word, clock)
        files = PhotoStore(config_dir / "covers")
        for cover_id in ids:
            files.remove(cover_id)
        return removed
    finally:
        os.close(held)


def _remove_records(database: Database, word: str, clock: Clock) -> tuple[int, list[str]]:
    registry = load_registry(MODULES)
    removed = 0
    with database.write() as connection:
        rows = connection.execute(
            "SELECT id, deleted_at FROM covers WHERE source = ?", (word,)
        ).fetchall()
        if rows:
            # In the name of the first account, so that phones learn of it.
            first = connection.execute("SELECT id FROM users ORDER BY created_at, rowid")
            asker = SignedInUser(first.fetchone()[0], "", "", False, 0, "")
            writer = Writer(connection, asker, clock.now(), registry)
        for row in rows:
            if row["deleted_at"] is None:
                cover = store.get(connection, "cover", row["id"])
                assert cover is not None  # noqa: S101 - just selected
                writer.remove("cover", cover, uuid4().hex)
                removed += 1
            else:  # out of its title's group: restoring the title must not revive it
                store.set_deletion(connection, "cover", row["id"], uuid4().hex)
    return removed, [row["id"] for row in rows]


def request(writer: Writer, category: Category, before: Record | None, after: Record) -> None:
    """Follow a change to a title: a new source means the old cover goes and one is queued.

    Sources are compared whether or not covers are being stored, so that a changed ID takes
    the old thing's cover with it either way. One is queued only when they are.
    """
    old = None if before is None else _key(_from_details(category, before["details"]))
    new = _key(_from_details(category, after["details"]))
    if old == new:
        return
    connection = writer.connection
    if before is not None:  # another thing now, so what was said of the old picture is over
        allow(connection, after["id"])
    cover = store.live_cover(connection, after["id"])
    if cover is not None:
        writer.remove("cover", cover, uuid4().hex)
    if new is None or not category.stores_covers or refused(connection, after["id"]):
        forget(connection, after["id"])
    else:
        queue(connection, after["id"], writer.user.id, int(writer.now.timestamp()))


def _adder(connection: sqlite3.Connection, title_id: str) -> str:
    """Who added the title; failing that, the first account."""
    row = connection.execute(
        "SELECT user_id FROM history WHERE entity_type = 'title' AND entity_id = ?"
        " AND action = 'create' ORDER BY id LIMIT 1",
        (title_id,),
    ).fetchone()
    if row is None:
        row = connection.execute("SELECT id FROM users ORDER BY created_at, rowid").fetchone()
    return str(row[0])


def counts(connection: sqlite3.Connection, registry: Registry) -> dict[str, int]:
    """How many covers are waited for, and how many were not found. No service is asked."""
    stored = [category.key for category in registry if category.stores_covers]
    marks = ", ".join("?" * len(stored))
    waiting, not_found = connection.execute(
        "SELECT COALESCE(SUM(j.state = 'waiting'), 0),"  # noqa: S608 - only placeholders
        " COALESCE(SUM(j.state != 'waiting' AND NOT EXISTS (SELECT 1 FROM covers c"
        "   WHERE c.title_id = j.title_id AND c.deleted_at IS NULL)), 0)"
        " FROM cover_jobs j JOIN titles t ON t.id = j.title_id"
        f" WHERE t.deleted_at IS NULL AND t.category IN ({marks})",
        stored,
    ).fetchone()
    return {"waiting": waiting, "not_found": not_found}


@dataclass(frozen=True)
class _Job:
    title_id: str
    user_id: str
    attempts: int
    category: str


class Covers:
    """The stored covers, and the worker that fetches them one at a time."""

    def __init__(
        self,
        database: Database,
        clock: Clock,
        registry: Registry,
        access: Access,
        files: PhotoStore,
    ) -> None:
        self.files = files
        self._database = database
        self._clock = clock
        self._registry = registry
        self._access = access
        self._tidied: float | None = None
        self._resting: dict[str, int] = {}  # category -> until

    def catch_up(self) -> int:
        """Ask once for the covers of what is already here. How many were asked for.

        For a category that stores covers and has not been looked through since it could, or
        since a new way of finding them came. Done in one write with the note that it is
        done, so a restart half-way neither repeats nor loses anything.
        """
        now = int(self._clock.now().timestamp())
        asked = 0
        with self._database.write() as connection:
            stored = dict(connection.execute("SELECT category, route FROM cover_backlog"))
            for category in self._registry:
                if category.cover is None:
                    continue
                if not category.stores_covers:  # switched on again, it counts as new
                    connection.execute(
                        "DELETE FROM cover_jobs WHERE title_id IN"
                        " (SELECT id FROM titles WHERE category = ?)",
                        (category.key,),
                    )
                    connection.execute(
                        "DELETE FROM cover_backlog WHERE category = ?", (category.key,)
                    )
                    continue
                # Without a setting its covers were fetched all along, the first way.
                done = stored.get(category.key, 0 if category.cover_setting else 1)
                if done >= category.cover_route:
                    continue
                asked += self._queue_all(connection, category, now)
                connection.execute(
                    "INSERT OR REPLACE INTO cover_backlog (category, route) VALUES (?, ?)",
                    (category.key, category.cover_route),
                )
        return asked

    def _queue_all(self, connection: sqlite3.Connection, category: Category, now: int) -> int:
        """Queue the titles of a category that have no cover and no picture somebody chose."""
        rows = connection.execute(
            "SELECT t.id, t.details, j.state, j.user_id FROM titles t"
            " LEFT JOIN cover_jobs j ON j.title_id = t.id"
            " WHERE t.category = ? AND t.deleted_at IS NULL"
            " AND NOT EXISTS (SELECT 1 FROM covers c"
            "   WHERE c.title_id = t.id AND c.deleted_at IS NULL)"
            " AND NOT EXISTS (SELECT 1 FROM cover_refusals r WHERE r.title_id = t.id)"
            " AND NOT EXISTS (SELECT 1 FROM photos p JOIN copies c ON c.id = p.copy_id"
            "   WHERE p.id = t.cover_photo_id AND p.deleted_at IS NULL AND c.deleted_at IS NULL)"
            " ORDER BY t.created_at, t.rowid",
            (category.key,),
        ).fetchall()
        asked = 0
        for row in rows:
            # A job that waits is left alone. Without a setting, only "none" is tried again.
            if row["state"] == "waiting" or (not category.cover_setting and row["state"] != "none"):
                continue
            if _from_details(category, json.loads(row["details"])) is None:
                continue
            # created_at 0: the queue takes the newest first, so this waits behind the rest.
            connection.execute(
                "INSERT OR REPLACE INTO cover_jobs"
                " (title_id, user_id, state, attempts, created_at, next_at)"
                " VALUES (?, ?, 'waiting', 0, 0, ?)",
                (row["id"], row["user_id"] or _adder(connection, row["id"]), now),
            )
            asked += 1
        return asked

    def step(self) -> bool:
        """Do one job that is due. ``False`` when there was none."""
        now = int(self._clock.now().timestamp())
        also: Sequence[str] = ()
        wanted: CoverRef | None = None
        # A category whose service wants to be left alone waits; the others go on.
        resting = [key for key, until in self._resting.items() if until > now]
        with self._database.read() as connection:
            # Newest first, so a record added by hand does not wait behind an import.
            row = self._due(connection, now, resting, 1)
            if row:
                job = _Job(*row[0])
                wanted = reference(self._registry, store.get(connection, "title", job.title_id))
                if wanted is not None and wanted.source.batch > 1:
                    also = self._others(connection, now, job, wanted)
        if not row:
            self._tidy(now)
            return False
        if wanted is None:
            with self._database.write() as connection:
                forget(connection, job.title_id)
            return True
        try:
            picture, processed = self._fetch(wanted, also)
            self._keep(job, wanted, picture, processed)
        except NotFound:
            self._give_up(job, wanted, "none", job.attempts, now)
        except Busy as busy:
            # Waiting is not failing.
            self._put_off(job, wanted, "waiting", job.attempts, now + busy.seconds)
            self._resting[job.category] = now + busy.seconds
        except NotConfigured:
            self._resting[job.category] = now + _NO_KEY_REST_SECONDS
        except Exception as error:
            if self._access.web.closed:  # the server is stopping
                return False
            if isinstance(error, LookupProblem | HTTPException):
                logger.warning("A cover could not be fetched: %s", type(error).__name__)
            else:
                logger.exception("A cover could not be stored")
            attempts = job.attempts + 1
            if attempts > len(_WAITS):
                self._give_up(job, wanted, "failed", attempts, now)
            else:
                later = now + _WAITS[attempts - 1] * 60
                self._put_off(job, wanted, "waiting", attempts, later)
            unreachable = isinstance(error, Failed) and not isinstance(error, Unreadable)
            if unreachable or isinstance(error, Refused):
                self._resting[job.category] = now + _REST_SECONDS
        return True

    def _due(
        self, connection: sqlite3.Connection, now: int, resting: list[str], most: int
    ) -> list[tuple[str, str, int, str]]:
        marks = ", ".join("?" * len(resting))
        rows = connection.execute(
            "SELECT j.title_id, j.user_id, j.attempts, t.category FROM cover_jobs j"  # noqa: S608
            " JOIN titles t ON t.id = j.title_id"
            " WHERE j.state = 'waiting' AND j.next_at <= ?"
            f" AND t.category NOT IN ({marks})"
            " ORDER BY j.created_at DESC, j.rowid DESC LIMIT ?",
            (now, *resting, most),
        )
        return [(row[0], row[1], row[2], row[3]) for row in rows]

    def _others(
        self, connection: sqlite3.Connection, now: int, job: _Job, wanted: CoverRef
    ) -> list[str]:
        """What else waits in this category and may be asked about in the same call."""
        batch = wanted.source.batch
        rows = connection.execute(
            "SELECT j.title_id FROM cover_jobs j JOIN titles t ON t.id = j.title_id"
            " WHERE j.state = 'waiting' AND j.next_at <= ? AND t.category = ?"
            " ORDER BY j.created_at DESC, j.rowid DESC LIMIT ?",
            (now, job.category, 3 * batch),
        ).fetchall()
        refs: dict[str, None] = {}
        for row in rows:
            other = reference(self._registry, store.get(connection, "title", row[0]))
            if other is not None and other.ref != wanted.ref:
                refs[other.ref] = None
        return list(refs)[: batch - 1]

    def _fetch(self, wanted: CoverRef, also: Sequence[str]) -> tuple[CoverPicture, Processed]:
        """The first picture that can be read. What is wrong with one is raised if none can."""
        problem: HTTPException | None = None
        for picture in wanted.source.pictures(self._access, wanted.ref, also):
            try:
                return picture, process(picture.data, FORMATS)
            except HTTPException as error:
                problem = error
        raise problem or NotFound("There is no picture")

    def _same(self, connection: sqlite3.Connection, job: _Job, wanted: CoverRef) -> bool:
        """Whether the title is still there and still wants this picture."""
        title = store.get(connection, "title", job.title_id)
        return _key(reference(self._registry, title)) == _key(wanted)

    def _put_off(
        self, job: _Job, wanted: CoverRef, state: str, attempts: int, next_at: int
    ) -> None:
        with self._database.write() as connection:
            if self._same(connection, job, wanted):
                connection.execute(
                    "UPDATE cover_jobs SET state = ?, attempts = ?, next_at = ? WHERE title_id = ?",
                    (state, attempts, next_at, job.title_id),
                )

    def _give_up(self, job: _Job, wanted: CoverRef, state: str, attempts: int, now: int) -> None:
        """No more tries. A title that has a cover keeps it, and nothing is left to say."""
        with self._database.write() as connection:
            if not self._same(connection, job, wanted):
                return
            if store.live_cover(connection, job.title_id) is not None:
                forget(connection, job.title_id)
            else:
                connection.execute(
                    "UPDATE cover_jobs SET state = ?, attempts = ?, next_at = ? WHERE title_id = ?",
                    (state, attempts, now, job.title_id),
                )

    def _keep(
        self, job: _Job, wanted: CoverRef, picture: CoverPicture, processed: Processed
    ) -> None:
        cover_id = str(uuid4())
        # The record is made in the name of whoever asked for it.
        asker = SignedInUser(job.user_id, "", "", False, 0, "")
        try:
            with self._database.write() as connection:
                asked = connection.execute(
                    "SELECT 1 FROM cover_jobs WHERE title_id = ?", (job.title_id,)
                ).fetchone()
                # No job left: somebody removed the cover meanwhile.
                if asked is None or not self._same(connection, job, wanted):
                    return
                writer = Writer(connection, asker, self._clock.now(), self._registry)
                old = store.live_cover(connection, job.title_id)
                if old is not None:
                    exact = old["source"] == wanted.source.key and old["ref"] == wanted.ref
                    if picture.album and exact:  # an album cover never replaces an exact one
                        forget(connection, job.title_id)
                        return
                    writer.remove("cover", old, uuid4().hex)
                self.files.write(cover_id, processed)
                writer.create(
                    "cover",
                    {
                        **writer.fresh(cover_id),
                        "title_id": job.title_id,
                        "source": wanted.source.key + (store.ALBUM if picture.album else ""),
                        "ref": wanted.ref,
                        "width": processed.width,
                        "height": processed.height,
                    },
                )
                forget(connection, job.title_id)
        except BaseException:
            self.files.remove(cover_id)
            raise

    def _tidy(self, now: int) -> None:
        if self._tidied is None or now - self._tidied >= _TIDY_EVERY_SECONDS:
            self._tidied = now
            self._access.cache.expire()
