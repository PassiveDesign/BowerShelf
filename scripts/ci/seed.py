"""Fill the large test server with 5,000 invented cards and a few of each other type.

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
RARITIES = ("common", "uncommon", "rare", "mythic")
# Fifty of each other type, with their initials and the details their fields require.
OTHERS = (
    ("vinyl", "V"),
    ("cd", "C"),
    ("book", "B"),
    ("video_game", "VG"),
    ("board_game", "BG"),
)
FEW = 50
# Records without the word the searches look for, to pick among.
PRESSINGS = 5000
GENRES = (
    "Ambient",
    "Blues",
    "Classical",
    "Dub",
    "Folk",
    "Funk",
    "Jazz",
    "Pop",
    "Rock",
    "Soul",
)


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

        def put(category: str, name: str, details: Record, held: Record) -> None:
            title: Record = {
                **writer.fresh(canonical_id(None)),
                "category": category,
                "name": name,
                "year": None,
                "barcodes": [],
                "details": details,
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
                "details": held,
                "details_version": 1,
            }
            writer.create("copy", copy)

        for number in range(1, TITLES + 1):
            details = {
                "set_code": "inv",
                "collector_number": str(number),
                "rarity": RARITIES[number % len(RARITIES)],
            }
            put("magic", f"Title {number:04d}", details, {"finish": "nonfoil", "language": "en"})
        for category, initials in OTHERS:
            for number in range(1, FEW + 1):
                put(category, f"Title {initials}{number:02d}", {}, {})
        for number in range(1, PRESSINGS + 1):
            pressed = {"artists": ["Artist One"], "genres": [GENRES[number % len(GENRES)]]}
            put("vinyl", f"Pressing {number:04d}", pressed, {})
    print(f"seeded {TITLES} cards, {PRESSINGS} records and {FEW * len(OTHERS)} other titles")


if __name__ == "__main__":
    main()
