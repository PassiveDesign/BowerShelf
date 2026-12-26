"""Fill the large test server with 5,000 invented titles.

Piped into the running container: ``docker exec -i ... python - < scripts/ci/seed.py``.
"""

from pathlib import Path

from bowershelf.categories.registry import MODULES, load_registry
from bowershelf.clock import SystemClock
from bowershelf.db import Database
from bowershelf.ids import canonical_id
from bowershelf.security.sessions import SignedInUser
from bowershelf.store import Record
from bowershelf.writer import Writer

TITLES = 5000
GENRES = ("Jazz", "Rock", "Folk", "Pop")


def main() -> None:
    database = Database(Path("/config/bowershelf.db"))
    registry = load_registry(MODULES)
    with database.write() as connection:
        row = connection.execute(
            "SELECT id, username, display_name, is_admin, version FROM users"
            " ORDER BY created_at, rowid LIMIT 1"
        ).fetchone()
        user = SignedInUser(
            row["id"],
            row["username"],
            row["display_name"],
            bool(row["is_admin"]),
            row["version"],
            "",
        )
        writer = Writer(connection, user, SystemClock().now(), registry)
        for number in range(1, TITLES + 1):
            title: Record = {
                **writer.fresh(canonical_id(None)),
                "category": "vinyl",
                "name": f"Title {number:04d}",
                "year": None,
                "barcodes": [],
                "details": {"genres": [GENRES[number % len(GENRES)]]},
                "details_version": 1,
                "cover_photo_id": None,
            }
            writer.create("title", title)
            copy: Record = {
                **writer.fresh(canonical_id(None)),
                "title_id": title["id"],
                "owner": "shared",
                "location_id": None,
                "quantity": 1,
                "price_cents": None,
                "currency": None,
                "purchase_date": None,
                "bought_from": None,
                "notes": None,
                "details": {},
                "details_version": 1,
            }
            writer.create("copy", copy)
    print(f"seeded {TITLES} titles")


if __name__ == "__main__":
    main()
