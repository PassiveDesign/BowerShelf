"""Covers as v1.3.0 leaves them after an outage, and what has become of them.

Piped into the image's own Python: ``make`` with BowerShelf stopped, ``show`` at any time.
The three titles are the ones ``household.py covered`` adds.
"""

import sqlite3
import sys
import time

DATABASE = "/config/bowershelf.db"
# name: the job v1.3.0 would hold, as (state, attempts). None: somebody removed the cover.
JOBS: dict[str, tuple[str, int] | None] = {
    "Waiting Album": ("waiting", 2),
    "Failed Album": ("failed", 6),
    "Refused Album": None,
}


def make(connection: sqlite3.Connection) -> None:
    now = int(time.time())
    user = connection.execute("SELECT id FROM users WHERE username = 'first'").fetchone()[0]
    for name, job in JOBS.items():
        title = connection.execute("SELECT id FROM titles WHERE name = ?", (name,)).fetchone()[0]
        connection.execute("DELETE FROM cover_jobs WHERE title_id = ?", (title,))
        if job is None:
            connection.execute(
                "INSERT INTO cover_refusals (title_id, source, user_id, at)"
                " VALUES (?, 'discogs', ?, '2026-01-01T00:00:00Z')",
                (title, user),
            )
        else:
            connection.execute(
                "INSERT INTO cover_jobs"
                " (title_id, user_id, state, attempts, created_at, next_at)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (title, user, *job, now, now),
            )
    connection.commit()


def show(connection: sqlite3.Connection) -> None:
    for name in sorted(JOBS):
        row = connection.execute(
            "SELECT j.state, j.attempts FROM titles t JOIN cover_jobs j ON j.title_id = t.id"
            " WHERE t.name = ?",
            (name,),
        ).fetchone()
        print(f"{name}: {'none' if row is None else f'{row[0]} {row[1]}'}")


if __name__ == "__main__":
    opened = sqlite3.connect(DATABASE)
    {"make": make, "show": show}[sys.argv[1]](opened)
    opened.close()
