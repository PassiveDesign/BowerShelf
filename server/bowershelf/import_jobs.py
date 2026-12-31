"""An account's import, done in the background: one call to the service at a time.

The account's name is held in memory until the collection has arrived, and is then dropped.
It is never written down, and nothing here logs a message or a traceback, since either
could hold the address that was called.
"""

import hashlib
import itertools
import json
import logging
import math
import sqlite3
import threading
from dataclasses import asdict, dataclass, field
from typing import Any

from pydantic import ValidationError

from bowershelf.categories.contract import (
    AccountImport,
    Category,
    ImportRow,
    Listing,
    Several,
)
from bowershelf.categories.registry import Registry
from bowershelf.clock import Clock
from bowershelf.db import Database
from bowershelf.lookups.contract import (
    Access,
    Busy,
    Found,
    Hidden,
    LookupProblem,
    NoAccount,
    NotConfigured,
    Queued,
    Refused,
    Trouble,
    Unreadable,
)

logger = logging.getLogger("bowershelf")

# The waits, in seconds. The service's own pause between calls comes on top.
QUEUED_WAITS = (5, 10, 20, 30)  # the last one stays
QUEUED_LIMIT = 600
AGAIN_AFTER = 10  # after a reply that failed or cannot be read
MOST_BUSY = 4  # in a row
MOST_FAILURES = 3  # in a row
KEPT_SECONDS = 24 * 60 * 60  # a job that is no longer working
_TIDY_EVERY_SECONDS = 60
WORKING = ("asking", "details")

# What a job says when it cannot go on. The service's own words are never repeated.
_MESSAGES = {
    "unknown_account": "{label} does not know that username. Check the spelling",
    "hidden": "{label} did not show that collection. It may be private",
    "refused": "{label} refused: this server's key was not accepted, or the collection is"
    " private. Settings, Lookups, Check tells which",
    "empty": "{label} says that this username owns nothing. Nothing here was changed",
    "unreadable": "{label}'s reply was cut short or cannot be read. Nothing here was changed."
    " Try again",
    "busy": "{label} is too busy. Nothing here was changed. Try again later",
    "waited_too_long": "{label} did not have this collection ready within 10 minutes. Nothing"
    " here was changed. Try again later",
    "failed": "{label} could not be reached. Nothing here was changed. Try again",
    "trouble": "{label} had a problem. Nothing here was changed. Try again later",
    "too_many": "That collection has more than {most} entries, more than can be brought in",
    "interrupted": "BowerShelf restarted before the collection had arrived. Start again",
}
# Why a row has no details.
_REASONS = {
    "refused": "{label} refused this server's key",
    "unreadable": "{label}'s reply was cut short or cannot be read",
    "busy": "{label} is too busy. Try again later",
    "failed": "{label} could not be reached",
    "trouble": "{label} had a problem. Try again later",
    "missing": "{label} has no details for this game",
    "no_key": "{label} has no key on this server",
    "unfit": "The details do not fit this type",
}


# A row's details as they are stored: what was found, or why not, or the choices.
_Answer = tuple[str | None, str | None, str | None]


class Working(Exception):
    """Another import of this person's is still at work."""


class Taken(Exception):
    """That id is someone else's."""


class NotReady(Exception):
    """The job is not in a state for that."""


@dataclass
class _Run:
    """A working job, in memory."""

    id: str
    category: Category
    spec: AccountImport
    next_at: float
    turn: int
    account: str = field(default="", repr=False)
    listings: dict[str, Listing] = field(default_factory=dict, repr=False)
    queued: int = 0  # times this part was queued
    waited: float = 0  # seconds of waiting for queued parts, in all
    busy: int = 0  # in a row
    failures: int = 0  # in a row, asking
    retried: bool = False  # the batch being asked for was lost once
    lost: int = 0  # batches lost in a row
    pause_until: float = 0


def _code(problem: LookupProblem) -> str:
    kinds: tuple[tuple[type[LookupProblem], str], ...] = (
        (NoAccount, "unknown_account"),
        (Hidden, "hidden"),
        (Refused, "refused"),
        (NotConfigured, "no_key"),
        (Unreadable, "unreadable"),
        (Trouble, "trouble"),
    )
    return next((code for kind, code in kinds if isinstance(problem, kind)), "failed")


def _asked(spec: AccountImport) -> str:
    """Who is asked about the rows' details."""
    return (spec.details_vendor or spec.vendor).label


class ImportJobs:
    def __init__(
        self, database: Database, clock: Clock, registry: Registry, access: Access
    ) -> None:
        self._database = database
        self._clock = clock
        self._registry = registry
        self._access = access
        self._lock = threading.Lock()  # for _runs only: never held over a call or a write
        self._runs: dict[str, _Run] = {}
        self._turns = itertools.count()
        self._tidied: float | None = None
        self._resume()

    def _now(self) -> float:
        return self._clock.now().timestamp()

    def _spec(self, category: str, importer: str) -> tuple[Category, AccountImport] | None:
        found = self._registry.get(category)
        if found is None:
            return None
        return next(((found, spec) for spec in found.accounts if spec.key == importer), None)

    def _resume(self) -> None:
        """After a start: go on with what needs no account name, and end what does."""
        resumed = []
        with self._database.write() as connection:
            jobs = connection.execute(
                "SELECT id, category, importer, state FROM import_jobs ORDER BY changed_at"
            ).fetchall()
            for job in jobs:
                known = self._spec(job["category"], job["importer"])
                if known is None:
                    connection.execute("DELETE FROM import_jobs WHERE id = ?", (job["id"],))
                elif job["state"] == "asking":
                    self._fail(connection, job["id"], "interrupted", known[1])
                elif job["state"] == "details":
                    resumed.append((job["id"], *known))
        for job_id, category, spec in resumed:
            self._add(_Run(job_id, category, spec, self._now(), next(self._turns)))

    def _add(self, run: _Run) -> None:
        with self._lock:
            self._runs[run.id] = run

    def _forget(self, job_id: str) -> None:
        with self._lock:
            self._runs.pop(job_id, None)

    # What people ask of a job.

    def start(
        self,
        job_id: str,
        user_id: str,
        category: Category,
        spec: AccountImport,
        account: str,
        owner: str,
        location_id: str | None,
    ) -> bool:
        """``False`` when this job was started before. ``Working`` while another is at work."""
        with self._database.write() as connection:
            held = connection.execute(
                "SELECT id, state FROM import_jobs WHERE user_id = ?", (user_id,)
            ).fetchone()
            if held is not None and held["id"] == job_id:
                return False
            if held is not None and held["state"] in WORKING:
                raise Working
            if connection.execute("SELECT 1 FROM import_jobs WHERE id = ?", (job_id,)).fetchone():
                raise Taken
            connection.execute("DELETE FROM import_jobs WHERE user_id = ?", (user_id,))
            connection.execute(
                "INSERT INTO import_jobs (id, user_id, category, importer, owner, location_id,"
                " state, changed_at) VALUES (?, ?, ?, ?, ?, ?, 'asking', ?)",
                (job_id, user_id, category.key, spec.key, owner, location_id, int(self._now())),
            )
        run = _Run(job_id, category, spec, self._now(), next(self._turns), account=account)
        self._add(run)
        return True

    def again(self, job_id: str, user_id: str) -> None:
        """Ask once more for the rows whose details could not be had."""
        with self._database.write() as connection:
            job = connection.execute(
                "SELECT category, importer, state FROM import_jobs WHERE id = ? AND user_id = ?",
                (job_id, user_id),
            ).fetchone()
            if job is not None and job["state"] == "details":
                return  # a second tap
            known = None if job is None else self._spec(job["category"], job["importer"])
            if job is None or job["state"] != "ready" or known is None:
                raise NotReady
            connection.execute(
                "UPDATE import_job_rows SET reason = NULL WHERE job_id = ?", (job_id,)
            )
            connection.execute(
                "UPDATE import_jobs SET state = 'details', changed_at = ? WHERE id = ?",
                (int(self._now()), job_id),
            )
        self._add(_Run(job_id, *known, self._now(), next(self._turns)))

    def drop(self, job_id: str, user_id: str) -> bool:
        with self._database.write() as connection:
            removed = connection.execute(
                "DELETE FROM import_jobs WHERE id = ? AND user_id = ?", (job_id, user_id)
            ).rowcount
        if removed:
            self._forget(job_id)
        return bool(removed)

    def view(self, connection: sqlite3.Connection, user_id: str) -> dict[str, Any] | None:
        job = connection.execute(
            "SELECT id, category, importer, owner, location_id, state, code, message, result"
            " FROM import_jobs WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        if job is None:
            return None
        done, total = connection.execute(
            "SELECT COALESCE(SUM(found IS NOT NULL OR reason IS NOT NULL OR options IS NOT NULL"
            " OR json_extract(row, '$.problem') <> ''), 0), COUNT(*)"
            " FROM import_job_rows WHERE job_id = ?",
            (job["id"],),
        ).fetchone()
        with self._lock:
            run = self._runs.get(job["id"])
        pause = 0 if run is None else max(0, math.ceil(run.pause_until - self._now()))
        result = None if job["result"] is None else json.loads(job["result"])
        return {**dict(job), "result": result, "done": done, "total": total, "pause": pause}

    def unknown_reason(self, spec: AccountImport) -> str:
        """What a row says when whoever is asked about it does not know it."""
        return _REASONS["missing"].format(label=_asked(spec))

    def load(
        self, connection: sqlite3.Connection, job_id: str
    ) -> tuple[list[ImportRow], dict[int, Found | Several | str]]:
        """The stored rows, and by line what was found or why not."""
        rows: list[ImportRow] = []
        matches: dict[int, Found | Several | str] = {}
        for stored in connection.execute(
            "SELECT line, row, found, reason, options FROM import_job_rows"
            " WHERE job_id = ? ORDER BY line",
            (job_id,),
        ):
            values = json.loads(stored["row"])
            rows.append(ImportRow(**{**values, "wants": tuple(values["wants"])}))
            if stored["found"] is not None:
                matches[stored["line"]] = Found(**json.loads(stored["found"]))
            elif stored["options"] is not None:
                options = json.loads(stored["options"])
                matches[stored["line"]] = Several(tuple(Found(**one) for one in options))
            elif stored["reason"] is not None:
                matches[stored["line"]] = stored["reason"]
        return rows, matches

    # The worker.

    def step(self) -> float | None:
        """One call for the job whose turn it is. Else the seconds to wait, if any wait."""
        with self._lock:
            run = min(self._runs.values(), key=lambda one: (one.next_at, one.turn), default=None)
        now = self._now()
        if run is None:
            self._tidy(now)
            return None
        if run.next_at > now:
            return run.next_at - now
        try:
            if run.account:
                self._ask(run)
            else:
                self._details(run)
        except Exception as error:
            if self._access.web.closed:  # the server is stopping: nothing is written
                return 1
            logger.error("An import stopped: %s", type(error).__name__)
            self._end(run, "failed")
        run.turn = next(self._turns)
        return 0

    def _tidy(self, now: float) -> None:
        if self._tidied is not None and now - self._tidied < _TIDY_EVERY_SECONDS:
            return
        self._tidied = now
        with self._database.write() as connection:
            connection.execute(
                "DELETE FROM import_jobs WHERE state IN ('ready', 'failed', 'done')"
                " AND changed_at <= ?",
                (int(now) - KEPT_SECONDS,),
            )

    def _fail(
        self, connection: sqlite3.Connection, job_id: str, code: str, spec: AccountImport
    ) -> None:
        # A list without a key is refused before any job; one withdrawn since reads so too.
        code = "refused" if code == "no_key" else code
        words = spec.messages.get(code, _MESSAGES[code])
        message = words.format(label=spec.vendor.label, most=spec.most)
        connection.execute(
            "UPDATE import_jobs SET state = 'failed', code = ?, message = ?, changed_at = ?"
            " WHERE id = ?",
            (code, message, int(self._now()), job_id),
        )
        connection.execute("DELETE FROM import_job_rows WHERE job_id = ?", (job_id,))

    def _end(self, run: _Run, code: str) -> None:
        with self._database.write() as connection:
            if connection.execute(
                "SELECT 1 FROM import_jobs WHERE id = ? AND state IN ('asking', 'details')",
                (run.id,),
            ).fetchone():
                self._fail(connection, run.id, code, run.spec)
        self._forget(run.id)

    def _busy(self, run: _Run, busy: Busy) -> bool:
        """Wait as long as it says. ``False`` when it has said so too often."""
        run.busy += 1
        if run.busy >= MOST_BUSY:
            return False
        run.next_at = run.pause_until = self._now() + busy.seconds
        return True

    def _ask(self, run: _Run) -> None:
        part = next(part for part in run.spec.parts if part not in run.listings)
        try:
            listing = run.spec.ask(self._access, run.account, part)
        except Queued:
            run.busy = run.failures = 0
            if run.waited >= QUEUED_LIMIT:
                return self._end(run, "waited_too_long")
            wait = QUEUED_WAITS[min(run.queued, len(QUEUED_WAITS) - 1)]
            run.queued += 1
            run.waited += wait
            run.next_at = self._now() + wait
            return None
        except LookupProblem as problem:
            if self._access.web.closed:
                return None
            if isinstance(problem, Busy):
                if not self._busy(run, problem):
                    self._end(run, "busy")
                return None
            code = _code(problem)
            run.busy = 0
            if code in ("unreadable", "failed", "trouble"):
                run.failures += 1
                if run.failures < MOST_FAILURES:
                    run.next_at = self._now() + AGAIN_AFTER
                    return None
            self._end(run, code)
            return None
        if self._access.web.closed:
            return None
        run.listings[part] = listing
        run.queued = run.busy = run.failures = 0
        run.next_at = self._now()
        if len(run.listings) == len(run.spec.parts):
            try:
                self._store(run)
            except LookupProblem as problem:  # asking the same again would answer the same
                self._end(run, _code(problem))
        return None

    def _store(self, run: _Run) -> None:
        """Both replies are in: keep the rows, and drop the account's name."""
        collected = run.spec.join(run.listings)
        run.account = ""
        run.listings = {}
        if not collected.rows:
            return self._end(run, "empty")
        if len(collected.rows) > run.spec.most:
            return self._end(run, "too_many")
        refs = list(dict.fromkeys(row.wants[0] for row in collected.rows if row.wants))
        cached = run.spec.cached(self._access, refs)
        stored = []
        open_rows = 0
        for row in collected.rows:
            ref = row.wants[0] if row.wants else ""
            answer = self._checked(run, cached[ref]) if ref in cached else (None, None, None)
            open_rows += not row.problem and answer == (None, None, None)
            stored.append((run.id, row.line, ref, json.dumps(asdict(row)), *answer))
        notes = [[None, note] for note in collected.notes]
        notes += [[prefix, note] for prefix, note in collected.absent]
        keys = sorted(row.row_key for row in collected.rows)
        content = hashlib.sha256(json.dumps(keys).encode()).hexdigest()
        with self._database.write() as connection:
            kept = connection.execute(
                "UPDATE import_jobs SET state = ?, notes = ?, doubtful = ?, content = ?,"
                " changed_at = ? WHERE id = ? AND state = 'asking'",
                (
                    "details" if open_rows else "ready",
                    json.dumps(notes),
                    json.dumps(collected.doubtful),
                    content,
                    int(self._now()),
                    run.id,
                ),
            ).rowcount
            if kept:
                connection.executemany(
                    "INSERT INTO import_job_rows (job_id, line, ref, row, found, reason, options)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?)",
                    stored,
                )
        if not kept or not open_rows:
            self._forget(run.id)
        return None

    def _checked(self, run: _Run, found: Found | Several) -> _Answer:
        """What to store of what was found: it, the choices, or why it cannot be used."""
        options = found.options if isinstance(found, Several) else (found,)
        try:
            for one in options:
                run.category.title_details.model_validate(one.details)
        except ValidationError:
            return None, _REASONS["unfit"], None
        if isinstance(found, Several):
            return None, None, json.dumps([asdict(one) for one in options])
        return json.dumps(asdict(found)), None, None

    def _open(self, run: _Run) -> list[str]:
        """The ids that still have neither details nor a reason."""
        with self._database.read() as connection:
            rows = connection.execute(
                "SELECT ref FROM import_job_rows WHERE job_id = ? AND ref <> ''"
                " AND found IS NULL AND reason IS NULL AND options IS NULL ORDER BY line",
                (run.id,),
            ).fetchall()
        return list(dict.fromkeys(row["ref"] for row in rows))

    def _details(self, run: _Run) -> None:
        refs = self._open(run)
        batch = refs[: run.spec.batch]
        if not batch:
            return self._write(run, {}, ready=True)
        try:
            found = run.spec.fetch(self._access, batch)
        except LookupProblem as problem:
            if self._access.web.closed:
                return None
            if isinstance(problem, Busy):
                if not self._busy(run, problem):
                    self._give_up(run, refs, "busy")
                return None
            code = _code(problem)
            run.busy = 0
            if code in ("refused", "no_key"):
                return self._give_up(run, refs, code)
            if not run.retried:
                run.retried = True
                run.next_at = self._now() + AGAIN_AFTER
                return None
            run.retried = False
            run.lost += 1
            # A library keeps what has no details, so there is no need to wait for them.
            if run.lost >= MOST_FAILURES or run.spec.library is not None:
                return self._give_up(run, refs, code)
            run.next_at = self._now()
            reason = _REASONS[code].format(label=_asked(run.spec))
            return self._write(
                run, {ref: (None, reason, None) for ref in batch}, ready=len(batch) == len(refs)
            )
        if self._access.web.closed:
            return None
        run.busy = run.lost = 0
        run.retried = False
        run.next_at = self._now()
        missing = _REASONS["missing"].format(label=_asked(run.spec))
        answers = {
            ref: self._checked(run, found[ref]) if ref in found else (None, missing, None)
            for ref in batch
        }
        return self._write(run, answers, ready=len(batch) == len(refs))

    def _give_up(self, run: _Run, refs: list[str], code: str) -> None:
        reason = _REASONS[code].format(label=_asked(run.spec))
        self._write(run, {ref: (None, reason, None) for ref in refs}, ready=True)

    def _write(self, run: _Run, answers: dict[str, _Answer], *, ready: bool) -> None:
        with self._database.write() as connection:
            kept = connection.execute(
                "UPDATE import_jobs SET state = ?, changed_at = ?"
                " WHERE id = ? AND state = 'details'",
                ("ready" if ready else "details", int(self._now()), run.id),
            ).rowcount
            if kept:
                connection.executemany(
                    "UPDATE import_job_rows INDEXED BY import_job_rows_ref"
                    " SET found = ?, reason = ?, options = ?"
                    " WHERE job_id = ? AND ref = ?",
                    [(*answer, run.id, ref) for ref, answer in answers.items()],
                )
        if ready or not kept:  # finished, or dropped or replaced meanwhile
            self._forget(run.id)
