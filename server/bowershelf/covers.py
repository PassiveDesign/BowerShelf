"""A title's cover from a vendor: asked for in a queue, fetched by one worker, kept on disk.

A cover is its own record, so a title's version does not move when its picture arrives
and the first edit after adding is not refused as stale.
"""

import logging
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import uuid4

from fastapi import HTTPException

from bowershelf import store
from bowershelf.categories.contract import Category
from bowershelf.categories.registry import Registry
from bowershelf.clock import Clock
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


def request(writer: Writer, category: Category, before: Record | None, after: Record) -> None:
    """Follow a change to a title: a new source means the old cover goes and one is queued.

    Sources are compared whether or not covers are being stored, so that a changed ID takes
    the old thing's cover with it either way. One is queued only when they are.
    """
    old = None if before is None else _key(_from_details(category, before["details"]))
    new = _key(_from_details(category, after["details"]))
    if old == new:
        return
    cover = store.live_cover(writer.connection, after["id"])
    if cover is not None:
        writer.remove("cover", cover, uuid4().hex)
    if new is None or not category.stores_covers:
        forget(writer.connection, after["id"])
    else:
        queue(writer.connection, after["id"], writer.user.id, int(writer.now.timestamp()))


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
