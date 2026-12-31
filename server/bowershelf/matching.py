"""Looking up later what a library import brought in without details.

A game stays as it came in until whoever is asked can say what it is: however long that takes,
since nothing is given up. Only empty fields are filled, the name stays, and two titles that
turn out to be one game are flagged for a person, never merged.
"""

import logging
from dataclasses import dataclass
from uuid import uuid4

from pydantic import ValidationError

from bowershelf import duplicates, store
from bowershelf.categories.contract import AccountImport, Category, Several
from bowershelf.categories.registry import Registry
from bowershelf.clock import Clock
from bowershelf.db import Database
from bowershelf.lookups.contract import Access, Found, LookupProblem
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer

logger = logging.getLogger("bowershelf")

# Minutes before the next try after trouble, in a row. The last one stays.
WAITS = (1, 5, 30, 120, 360, 360)
UNKNOWN_AGAIN = 30 * 24 * 60 * 60  # seconds until what was not known is asked about again
AT_ONCE = 200


@dataclass(frozen=True)
class _Job:
    title_id: str
    ref: str
    user_id: str


class Matching:
    def __init__(
        self, database: Database, clock: Clock, registry: Registry, access: Access
    ) -> None:
        self._database = database
        self._clock = clock
        self._registry = registry
        self._access = access
        # In memory only: after a start, everything is tried at once.
        self._failures = 0
        self._not_before = 0.0

    def _now(self) -> float:
        return self._clock.now().timestamp()

    def _library(self) -> list[tuple[Category, AccountImport]]:
        return [
            (category, spec)
            for category in self._registry
            for spec in category.accounts
            if spec.library is not None
        ]

    def _due(self, category: Category, spec: AccountImport) -> list[_Job]:
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT j.title_id, j.ref, j.user_id FROM match_jobs j"
                " JOIN titles t ON t.id = j.title_id"
                # A deleted title waits for as long as it can come back.
                " WHERE t.deleted_at IS NULL AND t.category = ? AND j.importer = ?"
                " AND j.state IN ('waiting', 'unknown') AND j.next_at <= ?"
                " ORDER BY j.next_at, j.title_id LIMIT ?",
                (category.key, spec.key, int(self._now()), AT_ONCE),
            ).fetchall()
        return [_Job(row["title_id"], row["ref"], row["user_id"]) for row in rows]

    def step(self) -> bool:
        """One question about up to 200 games. ``False`` when there is nothing to do now."""
        if self._now() < self._not_before:
            return False
        for category, spec in self._library():
            jobs = self._due(category, spec)
            if not jobs:
                continue
            try:
                found = spec.fetch(self._access, list(dict.fromkeys(job.ref for job in jobs)))
            except LookupProblem:
                if self._access.web.closed:
                    return False
                wait = WAITS[min(self._failures, len(WAITS) - 1)]
                self._failures += 1
                self._not_before = self._now() + wait * 60
                return False
            if self._access.web.closed:
                return False
            self._failures = 0
            self._write(category, spec, jobs, dict(found))
            return True
        return False

    def _write(
        self,
        category: Category,
        spec: AccountImport,
        jobs: list[_Job],
        found: dict[str, Found | Several],
    ) -> None:
        with self._database.write() as connection:
            for job in jobs:
                user = SignedInUser(job.user_id, "", "", False, 1, "")
                writer = Writer(connection, user, self._clock.now(), self._registry)
                self._one(writer, category, spec, job, found.get(job.ref))

    def _one(
        self,
        writer: Writer,
        category: Category,
        spec: AccountImport,
        job: _Job,
        answer: Found | Several | None,
    ) -> None:
        connection = writer.connection
        library = spec.library
        assert library is not None  # noqa: S101 - only asked about one
        title = store.get(connection, "title", job.title_id)
        if title is None or title["deleted_at"] is not None:
            return

        def keep(state: str, again: float) -> None:
            connection.execute(
                "UPDATE match_jobs SET state = ?, next_at = ? WHERE title_id = ?",
                (state, int(again), job.title_id),
            )

        def done() -> None:
            connection.execute("DELETE FROM match_jobs WHERE title_id = ?", (job.title_id,))

        # Somebody has said what it is meanwhile.
        if title["details"].get(library.matched_field) is not None:
            return done()
        if isinstance(answer, Several):
            return keep("several", self._now())
        if answer is None:
            return keep("unknown", self._now() + UNKNOWN_AGAIN)
        details = {**answer.details, **title["details"]}
        try:
            category.title_details.model_validate(details)
        except ValidationError:
            return keep("unknown", self._now() + UNKNOWN_AGAIN)
        year = answer.year if title["year"] is None else title["year"]
        writer.save("title", title, {**title, "details": details, "year": year})
        saved = store.get(connection, "title", job.title_id)
        assert saved is not None  # noqa: S101 - just written
        for other in duplicates.same_titles(connection, category, saved):
            flag = {
                **writer.fresh(str(uuid4())),
                "kind": "title",
                "first_id": other,
                "second_id": job.title_id,
            }
            writer.create("duplicate", flag)
        done()
