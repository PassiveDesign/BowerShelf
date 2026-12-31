"""Everything as one download, and each category as CSV.

An export is read from a copy of the database, so that a slow download holds nothing open on
the live one. Only the columns named here go out: no password hash, session, key, user name,
history, bin, lookup cache, vendor's picture or "someone is on it" mark.
"""

import csv
import io
import json
import logging
import re
import secrets
import shutil
import sqlite3
import threading
import zipfile
from collections.abc import Buffer, Generator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from bowershelf import __version__, store
from bowershelf.backups import DATABASE, SPARE, words_for_bytes
from bowershelf.categories.contract import Category
from bowershelf.categories.registry import Registry, export_columns
from bowershelf.clock import format_time
from bowershelf.db import copy_database
from bowershelf.photos import PhotoStore

logger = logging.getLogger("bowershelf")

FORMAT = "bowershelf-export"
AT_ONCE = 2
PREFIX = ".export-"
SHARED_NAME = "Shared"
_CHUNK = 1 << 20
# A spreadsheet would run a cell that starts like this, also behind quotes and spaces.
FORMULA = re.compile(r"^['\s]*[=+\-@\uff1d\uff0b\uff0d\uff20]|^['\s]*[\t\r\n]")

START = ("Title", "Year", "Barcodes")
END = (
    "Owner",
    "Quantity",
    "Location",
    "Price",
    "Currency",
    "Purchase date",
    "Bought from",
    "Notes",
    "Wanted by",
    "Photos",
    "Added",
    "Title ID",
    "Copy ID",
    "Last played",
    "Times played",
    "Ratings",
    "Statuses",
    "Hours on Steam",
    "Last played on Steam",
)


class Busy(Exception):
    """As many exports as are allowed are being made."""


class NoRoom(Exception):
    """There is no room for the copy an export is read from."""


def safe(text: str) -> str:
    """The text as a cell that no spreadsheet runs as a formula."""
    return f"'{text}" if FORMULA.match(text) else text


def price(cents: int | None) -> str | None:
    return None if cents is None else f"{cents // 100}.{cents % 100:02d}"


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return "; ".join(_text(item) for item in value)
    if isinstance(value, dict):
        return " ".join(_text(item) for item in value.values())
    return str(value)


def stars(half_stars: int) -> int | float:
    """3.5 for seven half stars, 4 for eight."""
    return half_stars // 2 if half_stars % 2 == 0 else half_stars / 2


def hours(minutes: int) -> float:
    """To one decimal, as they are shown."""
    return round(minutes / 60, 1)


def _from_steam(
    playtimes: list[store.Record], people: dict[str, str]
) -> tuple[list[str], list[str]]:
    """Each person's hours and latest date; several apps of one title are added up."""
    minutes: dict[str, int] = {}
    latest: dict[str, str] = {}
    for row in playtimes:
        if row["source"] != "steam":
            continue
        person = row["user_id"]
        minutes[person] = minutes.get(person, 0) + row["minutes"]
        if row["last_played_on"]:
            latest[person] = max(latest.get(person, ""), row["last_played_on"])
    return (
        [f"{people.get(person, '')}: {total / 60:.1f}" for person, total in minutes.items()],
        [f"{people.get(person, '')}: {latest[person]}" for person in minutes if person in latest],
    )


def clean_up(config_dir: Path) -> None:
    """Remove the copies that exports of a killed run left."""
    for left in config_dir.glob(f"{PREFIX}*"):
        left.unlink(missing_ok=True)


class Places:
    """The exports that may run at once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.taken = 0

    @property
    def busy(self) -> bool:
        return self.taken >= AT_ONCE

    def take(self) -> None:
        with self._lock:
            if self.busy:
                raise Busy
            self.taken += 1

    def give_back(self) -> None:
        with self._lock:
            self.taken -= 1


class Export:
    """One download: its place, its copy of the database and the connection to it.

    ``close`` frees all three, and may be called more than once.
    """

    def __init__(self, config_dir: Path, places: Places, registry: Registry, now: datetime) -> None:
        self.registry = registry
        self.now = now
        self._config = config_dir
        self._places = places
        self._copy = config_dir / f"{PREFIX}{secrets.token_hex(8)}"
        self._connection: sqlite3.Connection | None = None
        self._open = True
        places.take()
        try:
            self._room()
            copy_database(config_dir / DATABASE, self._copy)
            self._copy.chmod(0o600)
            # Each piece of a streamed reply may be made in another thread.
            self._connection = sqlite3.connect(self._copy, check_same_thread=False)
            self._connection.row_factory = sqlite3.Row
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        if not self._open:
            return
        self._open = False
        try:
            if self._connection is not None:
                self._connection.close()
            self._copy.unlink(missing_ok=True)
        finally:
            self._places.give_back()

    def _room(self) -> None:
        database = self._config / DATABASE
        size = sum(
            path.stat().st_size
            for path in (database, database.with_name(f"{DATABASE}-wal"))
            if path.exists()
        )
        needed = size * 105 // 100 + SPARE
        free = shutil.disk_usage(self._config).free
        if free < needed:
            raise NoRoom(
                f"There is not enough room for an export: it needs {words_for_bytes(needed)}"
                f" and {words_for_bytes(free)} is free"
            )

    @property
    def db(self) -> sqlite3.Connection:
        assert self._connection is not None  # noqa: S101 - only used while open
        return self._connection

    def people(self) -> dict[str, str]:
        rows = self.db.execute("SELECT id, display_name FROM users ORDER BY created_at, rowid")
        return {row["id"]: row["display_name"] for row in rows.fetchall()}

    def locations(self) -> dict[str, str]:
        return {place["id"]: place["name"] for place in store.list_locations(self.db)}

    def opinions(self, title_id: str) -> tuple[list[tuple[str, int]], list[tuple[str, str]]]:
        """Each person's rating, in half stars, and status of a title, in the order of people.
        Those taken back are left out.
        """
        order = {person: number for number, person in enumerate(self.people())}
        ratings = [
            (row["user_id"], row["half_stars"])
            for row in store.ratings_of(self.db, title_id)
            if row["half_stars"] is not None
        ]
        statuses = [
            (row["user_id"], row["status"])
            for row in store.statuses_of(self.db, title_id)
            if row["status"] is not None
        ]
        ratings.sort(key=lambda item: order.get(item[0], len(order)))
        statuses.sort(key=lambda item: order.get(item[0], len(order)))
        return ratings, statuses

    def playtimes(self, title_id: str) -> list[store.Record]:
        """In the order of people."""
        order = {person: number for number, person in enumerate(self.people())}
        found = store.playtimes_of(self.db, title_id)
        return sorted(found, key=lambda row: order.get(row["user_id"], len(order)))

    def title_ids(self, category: str | None = None) -> list[str]:
        rows = self.db.execute(
            "SELECT id FROM titles WHERE deleted_at IS NULL AND (?1 IS NULL OR category = ?1)"
            " ORDER BY name COLLATE NOCASE, id",
            (category,),
        )
        return [row["id"] for row in rows.fetchall()]

    def title(self, title_id: str) -> store.Record:
        found = store.get(self.db, "title", title_id)
        assert found is not None  # noqa: S101 - the id came from this copy
        return found


# Everything


def _photo_name(photo_id: str) -> str:
    return f"photos/{photo_id}.jpg"


def _public(record: store.Record) -> store.Record:
    return {name: value for name, value in record.items() if name != "deleted_at"}


@dataclass
class _Everything:
    export: Export
    photos: PhotoStore

    def __post_init__(self) -> None:
        self.people = self.export.people()
        self.places = self.export.locations()
        self.files: list[tuple[str, Path]] = []

    def owner(self, owner: str) -> dict[str, str | None]:
        if owner == store.SHARED:
            return {"owner": SHARED_NAME, "owner_id": None}
        return {"owner": self.people.get(owner), "owner_id": owner}

    def copy(self, copy: store.Record) -> dict[str, Any]:
        photos = []
        for photo in store.live_photos(self.export.db, copy["id"]):
            file = self.photos.path(photo["id"], "large")
            name = _photo_name(photo["id"]) if file.is_file() else None
            if name:
                self.files.append((name, file))
            photos.append(
                {key: photo[key] for key in ("id", "width", "height", "created_at")}
                | {"file": name}
            )
        return {
            **_public(copy),
            **self.owner(copy["owner"]),
            "location": self.places.get(copy["location_id"]),
            "price": price(copy["price_cents"]),
            "photos": photos,
        }

    def title(self, title_id: str) -> dict[str, Any]:
        record = self.export.title(title_id)
        category = self.export.registry.get(record["category"])
        ratings, statuses = self.export.opinions(title_id)
        return {
            **_public(record),
            "category_label": category.label if category else record["category"],
            "copies": [self.copy(copy) for copy in store.live_copies(self.export.db, title_id)],
            "wishlist": [
                {
                    "person": self.people.get(entry["user_id"]),
                    "priority": entry["priority"],
                    "target_price": price(entry["target_price_cents"]),
                    "currency": entry["currency"],
                    "link": entry["link"],
                    "notes": entry["notes"],
                }
                for entry in store.live_entries(self.export.db, title_id)
            ],
            "plays": [
                {
                    "id": play["id"],
                    "played_on": play["played_on"],
                    "people": [self.people.get(person) for person in play["user_ids"]],
                    "person_ids": play["user_ids"],
                }
                for play in store.live_plays(self.export.db, title_id)
            ],
            "ratings": [
                {"person": self.people.get(person), "stars": stars(value)}
                for person, value in ratings
            ],
            "statuses": [
                {"person": self.people.get(person), "status": value} for person, value in statuses
            ],
            "playtimes": [
                {
                    "person": self.people.get(row["user_id"]),
                    "source": row["source"],
                    "hours": hours(row["minutes"]),
                    "last_played_on": row["last_played_on"],
                }
                for row in self.export.playtimes(title_id)
            ],
        }

    def saved_barcodes(self) -> list[dict[str, Any]]:
        return [
            {key: scan[key] for key in ("id", "code", "note", "title_id", "created_at")}
            | self.owner(scan["owner"])
            for scan in store.live_scans(self.export.db)
        ]

    def document(self) -> Generator[str]:
        """``bowershelf.json``, a title at a time."""
        head = {
            "format": FORMAT,
            "version": 1,
            "app": __version__,
            "made_at": format_time(self.export.now),
            "people": [{"id": key, "name": name} for key, name in self.people.items()],
            "locations": [{"id": key, "name": name} for key, name in self.places.items()],
        }
        yield json.dumps(head, ensure_ascii=False)[:-1] + ', "titles": ['
        for number, title_id in enumerate(self.export.title_ids()):
            yield (
                ("," if number else "")
                + "\n"
                + json.dumps(self.title(title_id), ensure_ascii=False)
            )
        scans = json.dumps(self.saved_barcodes(), ensure_ascii=False)
        yield f'\n], "saved_barcodes": {scans}}}\n'


class _Sink(io.RawIOBase):
    """What a zip file writes, held only until it is sent. It cannot seek."""

    def __init__(self) -> None:
        self._held = bytearray()

    def writable(self) -> bool:
        return True

    def write(self, data: Buffer) -> int:
        before = len(self._held)
        self._held += data
        return len(self._held) - before

    def take(self) -> bytes:
        data = bytes(self._held)
        self._held.clear()
        return data


def everything(export: Export, photos: PhotoStore, made: datetime) -> Generator[bytes]:
    """The zip file, in pieces."""
    try:
        sink = _Sink()
        said = _Everything(export, photos)
        stamp = made.timetuple()[:6]

        def entry(name: str, compression: int) -> zipfile.ZipInfo:
            info = zipfile.ZipInfo(name, date_time=stamp)
            info.compress_type = compression
            info.external_attr = 0o644 << 16
            return info

        with zipfile.ZipFile(sink, "w") as archive:
            document = entry("bowershelf.json", zipfile.ZIP_DEFLATED)
            with archive.open(document, "w", force_zip64=True) as out:
                for piece in said.document():
                    out.write(piece.encode())
                    if data := sink.take():
                        yield data
            for name, path in said.files:
                try:
                    source = path.open("rb")
                except FileNotFoundError:
                    continue
                with source, archive.open(entry(name, zipfile.ZIP_STORED), "w") as out:
                    while chunk := source.read(_CHUNK):
                        out.write(chunk)
                        yield sink.take()
        yield sink.take()
    finally:
        export.close()


# One category, as CSV


def header(category: Category) -> list[str]:
    title, copy = export_columns(category)
    return [*START, *(name for _, name in title), *(name for _, name in copy), *END]


def _rows(export: Export, category: Category) -> Generator[list[str]]:
    title_fields, copy_fields = export_columns(category)
    people = export.people()
    places = export.locations()
    yield header(category)
    words = {spec.key: spec.label for spec in category.statuses}
    for title_id in export.title_ids(category.key):
        title = export.title(title_id)
        wanted = [
            people.get(entry["user_id"], "") for entry in store.live_entries(export.db, title_id)
        ]
        start = [title["name"], title["year"], title["barcodes"]]
        start += [title["details"].get(key) for key, _ in title_fields]
        plays = store.live_plays(export.db, title_id)
        ratings, statuses = export.opinions(title_id)
        of_title: list[Any] = [
            plays[0]["played_on"] if plays else None,
            len(plays) if category.plays else None,
            [f"{people.get(person, '')}: {stars(value)}" for person, value in ratings],
            [f"{people.get(person, '')}: {words.get(value, value)}" for person, value in statuses],
            *_from_steam(export.playtimes(title_id), people),
        ]
        copies: list[store.Record | None] = [*store.live_copies(export.db, title_id)]
        for copy in copies or [None]:
            if copy is None:
                held: list[Any] = [None] * (len(copy_fields) + 8)
                photos, added, copy_id = None, title["created_at"], None
            else:
                owner = copy["owner"]
                held = [copy["details"].get(key) for key, _ in copy_fields]
                held += [
                    SHARED_NAME if owner == store.SHARED else people.get(owner),
                    copy["quantity"],
                    places.get(copy["location_id"]),
                    price(copy["price_cents"]),
                    copy["currency"],
                    copy["purchase_date"],
                    copy["bought_from"],
                    copy["notes"],
                ]
                photos = len(store.live_photos(export.db, copy["id"]))
                added, copy_id = copy["created_at"], copy["id"]
            row = [*start, *held, wanted, photos, added, title_id, copy_id, *of_title]
            yield [safe(_text(value)) for value in row]


def category_csv(export: Export, category: Category) -> Generator[bytes]:
    """UTF-8 with a byte-order mark, one row for each copy."""
    try:
        line = io.StringIO()
        writer = csv.writer(line, quoting=csv.QUOTE_ALL, lineterminator="\r\n")
        line.write("\ufeff")
        for row in _rows(export, category):
            writer.writerow(row)
            if line.tell() >= 1 << 16:
                yield line.getvalue().encode()
                line.seek(0)
                line.truncate()
        yield line.getvalue().encode()
    finally:
        export.close()
