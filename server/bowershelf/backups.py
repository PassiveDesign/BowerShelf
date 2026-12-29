"""Backups in ``<config>/backups``: the database, and one copy of each picture.

Every backup is a folder with a copy of the database made by SQLite's own backup, a list of
the pictures it needs, and a manifest. The pictures are in one store beside them, named by
their content, so that an unchanged one is kept once. A folder gets its name only when
everything in it has been checked: until then it is not a backup.
"""

import errno
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, tzinfo
from pathlib import Path
from typing import Any, Literal

from bowershelf import __version__
from bowershelf.clock import Clock, format_time
from bowershelf.db import copy_database
from bowershelf.photos import FILES_LOCK, PhotoStore, Size

logger = logging.getLogger("bowershelf")

Kind = Literal["nightly", "asked", "upgrade"]

FORMAT = 1
KEEP = 14
NIGHTLY = time(3, 30)
FOLDER = "backups"
STORE = "pictures"
DATABASE = "bowershelf.db"
MANIFEST = "manifest.json"
LIST = "pictures.json"
STATUS = "backup-status.json"
SPARE = 64 * 1024 * 1024
OLD_AFTER = timedelta(hours=48)
RETRY_AFTER = timedelta(hours=1)
_NAME = re.compile(r"[0-9]{8}-[0-9]{6}Z-(?:nightly|asked|upgrade)(?:-([0-9]+))?")
_CHUNK = 1 << 20
# Which table holds the pictures of which folder, and how to find the title and the bin.
_PICTURES = (
    (
        "photos",
        "SELECT p.id, t.name, p.deleted_at IS NOT NULL OR c.deleted_at IS NOT NULL"
        " OR t.deleted_at IS NOT NULL FROM photos p JOIN copies c ON c.id = p.copy_id"
        " JOIN titles t ON t.id = c.title_id",
        "A photo of {name} is missing on the server. Delete that photo, then back up again",
    ),
    (
        "covers",
        "SELECT v.id, t.name, v.deleted_at IS NOT NULL OR t.deleted_at IS NOT NULL"
        " FROM covers v JOIN titles t ON t.id = v.title_id",
        "A cover of {name} is missing on the server. Open {name} and choose Look for the cover"
        " again or Remove this cover. If neither is there, edit it, clear its Discogs, Scryfall,"
        " Open Library or BoardGameGeek ID and save. You can type the ID back afterwards",
    ),
)
# Before an upgrade only the old version can run, and it offers no new look for a stored cover.
# Clearing the ID bins the cover, and a binned one is only noted.
_AT_UPGRADE = {
    "covers": "A cover of {name} is missing on the server. Start the version you had before, "
    "edit {name}, clear its Discogs ID, Scryfall ID, Open Library ID or BoardGameGeek ID and save. "
    "Then start this version again. You can type the ID back afterwards"
}
_SIZES: tuple[Size, ...] = ("large", "small")

README = """BowerShelf backups.

Each dated folder is one backup. The "pictures" folder holds the pictures they share, so
copy this whole folder, not one dated folder.

These files hold the accounts and are not encrypted.

To restore the newest one, on the machine that runs BowerShelf:

docker stop bowershelf && docker run --rm --volumes-from bowershelf \\
  "$(docker inspect -f '{{.Image}}' bowershelf)" restore latest && docker start bowershelf
"""


class BackupError(Exception):
    """Why there is no new backup, in words for the person."""


@dataclass(frozen=True)
class Picture:
    path: str  # below the configuration folder
    bytes: int
    sha256: str


@dataclass(frozen=True)
class Backup:
    name: str
    kind: str
    made_at: datetime
    schema: int
    database_bytes: int
    database_sha256: str
    picture_count: int
    picture_bytes: int
    picture_list_sha256: str
    counts: dict[str, int] = field(default_factory=dict)

    @property
    def bytes(self) -> int:
        return self.database_bytes + self.picture_bytes

    @property
    def order(self) -> tuple[datetime, int, str]:
        match = _NAME.fullmatch(self.name)
        return self.made_at, int(match[1] or 1) if match else 1, self.name


def digest(path: Path) -> str:
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def _length(path: Path) -> int:
    """The size of a file, or nothing if it has gone since it was found."""
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0


def words_for_bytes(count: float) -> str:
    for unit, size in (("GB", 1e9), ("MB", 1e6)):
        if count >= size:
            return f"{count / size:.1f} {unit}"
    return f"{count / 1e3:.0f} kB"


def stored(store: Path, sha256: str) -> Path:
    return store / sha256[:2] / f"{sha256}.jpg"


def _sync_folder(path: Path) -> None:
    try:
        handle = os.open(path, os.O_RDONLY)
        try:
            os.fsync(handle)
        finally:
            os.close(handle)
    except OSError:  # some file systems cannot
        logger.debug("A folder could not be synced")


def _private(path: Path, mode: int) -> None:
    try:
        path.chmod(mode)
    except OSError:  # a mounted share may keep its own
        logger.debug("The mode of a backup file could not be set")


def _folder(path: Path) -> None:
    path.mkdir(exist_ok=True)
    _private(path, 0o700)


def write_private(path: Path, data: bytes) -> None:
    """A whole file, on the disk, that only this user can read."""
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "wb") as file:
        file.write(data)
        file.flush()
        os.fsync(file.fileno())
    _private(path, 0o600)


def copy_private(source: Path, target: Path) -> str:
    """Copy a file through to the disk. Returns the hash of what was written."""
    hashed = hashlib.sha256()
    handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "wb") as out, source.open("rb") as file:
        while chunk := file.read(_CHUNK):
            hashed.update(chunk)
            out.write(chunk)
        out.flush()
        os.fsync(out.fileno())
    _private(target, 0o600)
    return hashed.hexdigest()


@contextmanager
def _opened(path: Path) -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(path, autocommit=True)
    try:
        yield connection
    finally:
        connection.close()


def examine(path: Path) -> tuple[int, dict[str, int]]:
    """A database copy's schema and the rows of each table, once it has passed SQLite's checks."""
    with _opened(path) as connection:
        if connection.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise BackupError("The database did not pass its check")
        if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
            raise BackupError("The database has records that point at nothing")
        schema = int(connection.execute("PRAGMA user_version").fetchone()[0])
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            " ORDER BY name"
        ).fetchall()
        counts = {
            table: connection.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0]  # noqa: S608
            for (table,) in tables
        }
    return schema, counts


def wanted_pictures(path: Path, upgrading: bool = False) -> Iterator[tuple[str, bool, str]]:
    """Each file the database names: its path, whether in the bin, and what to say if gone."""
    with _opened(path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master")}
        for table, query, missing in _PICTURES:
            if table not in tables:  # an old schema
                continue
            if upgrading:
                missing = _AT_UPGRADE.get(table, missing)
            for record_id, name, binned in connection.execute(query).fetchall():
                for size in _SIZES:
                    relative = PhotoStore(Path(table)).path(record_id, size).as_posix()
                    yield relative, bool(binned), missing.format(name=name)


def read_backup(folder: Path) -> Backup:
    """What a backup's manifest says. Raises ``ValueError`` or ``OSError`` if unreadable."""
    said = json.loads((folder / MANIFEST).read_text("utf-8"))
    try:
        if said["format"] != FORMAT:
            raise ValueError("not a format this program knows")
        return Backup(
            name=folder.name,
            kind=str(said["kind"]),
            made_at=datetime.fromisoformat(said["made_at"]),
            schema=int(said["schema"]),
            database_bytes=int(said["database"]["bytes"]),
            database_sha256=str(said["database"]["sha256"]),
            picture_count=int(said["pictures"]["count"]),
            picture_bytes=int(said["pictures"]["bytes"]),
            picture_list_sha256=str(said["pictures"]["sha256"]),
            counts={str(table): int(rows) for table, rows in said["counts"].items()},
        )
    except (KeyError, TypeError, AttributeError):
        raise ValueError("the manifest is incomplete") from None


def read_pictures(folder: Path) -> list[Picture]:
    try:
        return [
            Picture(str(item["path"]), int(item["bytes"]), str(item["sha256"]))
            for item in json.loads((folder / LIST).read_text("utf-8"))
        ]
    except (KeyError, TypeError):
        raise ValueError("the list of pictures is incomplete") from None


def _listed(folder: Path, backup: Backup) -> list[Picture]:
    """The list of pictures, after checking it and the database against the manifest."""
    database = folder / DATABASE
    if database.stat().st_size != backup.database_bytes or (
        digest(database) != backup.database_sha256
    ):
        raise BackupError("The database in this backup is damaged")
    if digest(folder / LIST) != backup.picture_list_sha256:
        raise BackupError("The list of pictures in this backup is damaged")
    return read_pictures(folder)


def _present(store: Path, pictures: list[Picture]) -> None:
    for picture in pictures:
        file = stored(store, picture.sha256)
        if not file.is_file() or file.stat().st_size != picture.bytes:
            raise BackupError("A picture is missing from this backup")


def verify(folder: Path, backup: Backup) -> None:
    """The full check, as before restoring it. Raises ``BackupError``."""
    store = folder.parent / STORE
    try:
        pictures = _listed(folder, backup)
        schema, counts = examine(folder / DATABASE)
        if schema != backup.schema or counts != backup.counts:
            raise BackupError("The database in this backup does not match its manifest")
        _present(store, pictures)
        for picture in pictures:
            if digest(stored(store, picture.sha256)) != picture.sha256:
                raise BackupError("A picture in this backup is damaged")
        named = {picture.path for picture in pictures}
        for path, binned, _ in wanted_pictures(folder / DATABASE):
            if not binned and path not in named:
                raise BackupError("A picture is missing from this backup")
    except (OSError, ValueError, sqlite3.Error):
        raise BackupError("This backup cannot be read") from None


class Backups:
    def __init__(self, config_dir: Path, clock: Clock, zone: tzinfo, zone_name: str) -> None:
        self.folder = config_dir / FOLDER
        self._config = config_dir
        self._clock = clock
        self._zone = zone
        self._zone_name = zone_name
        self._lock = threading.Lock()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None
        self._tried: datetime | None = None
        # What was last read from each folder, and what the files looked like then.
        self._read: dict[str, tuple[tuple[int, ...], Backup, list[Picture]]] = {}
        self._problem: dict[str, str] | None = self._read_problem()

    # What there is

    def _folders(self) -> list[Path]:
        try:
            return [path for path in self.folder.iterdir() if _NAME.fullmatch(path.name)]
        except OSError:
            return []

    def _good(self, folder: Path) -> Backup | None:
        """A readable manifest, and every file it names there with the recorded size."""
        try:
            stats = [(folder / name).stat() for name in (MANIFEST, LIST, DATABASE)]
            key = tuple(value for stat in stats for value in (stat.st_mtime_ns, stat.st_size))
            held = self._read.get(folder.name)
            if held is None or held[0] != key:
                held = (key, read_backup(folder), read_pictures(folder))
                self._read[folder.name] = held
            _, backup, pictures = held
            if stats[2].st_size != backup.database_bytes:
                return None
            _present(self.folder / STORE, pictures)
        except (OSError, ValueError, BackupError):
            return None
        return backup

    def good(self) -> list[Backup]:
        """Newest first."""
        found = [backup for folder in self._folders() if (backup := self._good(folder))]
        return sorted(found, key=lambda backup: backup.order, reverse=True)

    def damaged(self) -> list[str]:
        good = {backup.name for backup in self.good()}
        return sorted(path.name for path in self._folders() if path.name not in good)

    # Taking one

    @property
    def running(self) -> bool:
        return self._lock.locked()

    def start(self, kind: Kind) -> bool:
        """Take one in a thread. ``False`` when one is running."""
        if not self._lock.acquire(blocking=False):
            return False

        def work() -> None:
            try:
                self._take(kind)
            except BackupError:
                pass  # kept in the status, and logged
            finally:
                self._lock.release()

        self._thread = threading.Thread(target=work, name="backup", daemon=True)
        self._thread.start()
        return True

    def take(self, kind: Kind) -> Backup:
        with self._lock:
            return self._take(kind)

    def stop(self) -> None:
        """Ask a running one to end, and wait for it."""
        self._stopping.set()
        if self._thread is not None:
            self._thread.join(timeout=5)

    def _take(self, kind: Kind) -> Backup:
        self._tried = self._clock.now()
        making = self.folder / f".making-{secrets.token_hex(8)}"
        copy = self._config / f".backup-{secrets.token_hex(8)}"
        try:
            try:
                _folder(self.folder)
                self._clean()
                write_private(self.folder / "README.txt", README.encode())
                self._room()
                backup = self._make(kind, copy, making)
            finally:
                copy.unlink(missing_ok=True)
                shutil.rmtree(making, ignore_errors=True)
        except BackupError as error:
            self._failed(str(error))
            raise
        except Exception as error:
            message = self._explain(error)
            self._failed(message)
            raise BackupError(message) from error
        self._problem = None
        try:
            (self._config / STATUS).unlink(missing_ok=True)
            self._prune()
        except Exception:
            logger.exception("Old backups could not be removed")
        logger.info("Backup made: %s", backup.name)
        return backup

    def _explain(self, error: Exception) -> str:
        full = isinstance(error, OSError) and error.errno in (errno.ENOSPC, errno.EDQUOT)
        if full or (isinstance(error, sqlite3.Error) and "disk is full" in str(error)):
            return "There is not enough room for a backup"
        if isinstance(error, OSError) and error.errno in (errno.EACCES, errno.EPERM, errno.EROFS):
            return f"The backup folder cannot be written. It must belong to user {os.getuid()}"
        logger.exception("A backup failed")
        return "The backup could not be finished. The log says why"

    def _clean(self) -> None:
        """Remove what a killed run left behind."""
        for left in self.folder.glob(".making-*"):
            shutil.rmtree(left, ignore_errors=True)
        for left in self._config.glob(".backup-*"):
            left.unlink(missing_ok=True)

    def _room(self) -> None:
        database = self._config / DATABASE
        size = _length(database) + _length(database.with_name(DATABASE + "-wal"))
        # Pictures never change under their names, so one the last backup holds is not new.
        held: dict[str, Picture] = {}
        newest = self.good()
        if newest:
            held = {p.path: p for p in read_pictures(self.folder / newest[0].name)}
        new = 0
        for root in ("photos", "covers"):
            for path in (self._config / root).glob("*/*.jpg"):
                known = held.get(path.relative_to(self._config).as_posix())
                length = _length(path)
                if known is None or known.bytes != length:
                    new += length
        shared = self.folder.stat().st_dev == self._config.stat().st_dev
        for folder, needed in (
            (self.folder, size + new + (size if shared else 0)),
            (self._config, size),
        ):
            needed = needed * 105 // 100 + SPARE
            free = shutil.disk_usage(folder).free
            if free < needed:
                raise BackupError(
                    f"There is not enough room for a backup: it needs {words_for_bytes(needed)}"
                    f" and {words_for_bytes(free)} is free"
                )

    def _check_stop(self) -> None:
        if self._stopping.is_set():
            raise BackupError("The backup was stopped before it was finished")

    def _make(self, kind: Kind, copy: Path, making: Path) -> Backup:
        store = self.folder / STORE
        _folder(store)
        _folder(making)
        # Nothing the copy names may be removed while its pictures are read.
        with FILES_LOCK:
            copy_database(self._config / DATABASE, copy)
            _private(copy, 0o600)
            schema, counts = examine(copy)
            pictures, gone, written = self._store(copy, store, kind == "upgrade")
        database_hash = digest(copy)
        if copy_private(copy, making / DATABASE) != database_hash or (
            digest(making / DATABASE) != database_hash
        ):
            raise BackupError("The copy of the database did not read back as it was written")
        listed = json.dumps(
            [
                {"path": p.path, "bytes": p.bytes, "sha256": p.sha256}
                for p in sorted(pictures, key=lambda p: p.path)
            ]
        ).encode()
        write_private(making / LIST, listed)
        now = self._clock.now().replace(microsecond=0)
        backup = Backup(
            name="",
            kind=kind,
            made_at=now,
            schema=schema,
            database_bytes=(making / DATABASE).stat().st_size,
            database_sha256=database_hash,
            picture_count=len(pictures),
            picture_bytes=sum(p.bytes for p in pictures),
            picture_list_sha256=hashlib.sha256(listed).hexdigest(),
            counts=counts,
        )
        manifest: dict[str, Any] = {
            "format": FORMAT,
            "app": __version__,
            "kind": kind,
            "made_at": format_time(now),
            "schema": schema,
            "database": {"bytes": backup.database_bytes, "sha256": database_hash},
            "pictures": {
                "count": backup.picture_count,
                "bytes": backup.picture_bytes,
                "sha256": backup.picture_list_sha256,
            },
            "counts": counts,
        }
        if gone:
            manifest["gone"] = gone
        write_private(making / MANIFEST, json.dumps(manifest, indent=1).encode())
        _sync_folder(making)
        # Those found in the store were hashed there; these are read back.
        for sha256 in written:
            self._check_stop()
            if digest(stored(store, sha256)) != sha256:
                raise BackupError("A picture did not read back as it was written")
        _present(store, pictures)
        stamp = format_time(now).replace("-", "").replace(":", "").replace("T", "-")
        name, turn = f"{stamp}-{kind}", 1
        while (self.folder / name).exists():
            turn += 1
            name = f"{stamp}-{kind}-{turn}"
        making.rename(self.folder / name)
        _sync_folder(self.folder)
        return read_backup(self.folder / name)

    def _store(
        self, copy: Path, store: Path, upgrading: bool
    ) -> tuple[list[Picture], list[str], set[str]]:
        """Make sure the store holds every picture the copy names, each matching its name."""
        pictures: list[Picture] = []
        gone: list[str] = []
        written: set[str] = set()
        checked: set[str] = set()
        for path, binned, missing in wanted_pictures(copy, upgrading):
            self._check_stop()
            live = self._config / path
            try:
                sha256, length = digest(live), live.stat().st_size
            except FileNotFoundError:
                if not binned:
                    raise BackupError(missing) from None
                gone.append(path)
                continue
            pictures.append(Picture(path, length, sha256))
            if sha256 in checked:
                continue
            checked.add(sha256)
            target = stored(store, sha256)
            # Damaged in the store, whatever its size: written again from the live file.
            if target.is_file() and digest(target) == sha256:
                continue
            _folder(target.parent)
            part = target.with_name(target.name + ".part")
            if copy_private(live, part) != sha256:
                raise BackupError("A picture changed while it was being copied")
            part.replace(target)
            _sync_folder(target.parent)
            written.add(sha256)
        return pictures, gone, written

    # Keeping 14

    def _sound(self, backup: Backup) -> bool:
        folder = self.folder / backup.name
        try:
            _present(self.folder / STORE, _listed(folder, backup))
        except (OSError, ValueError, BackupError):
            return False
        return True

    def _prune(self) -> None:
        good = [backup for backup in self.good() if self._sound(backup)]
        kept = good[:KEEP]
        if not kept:
            return
        oldest = kept[-1].made_at
        names = {backup.name for backup in kept}
        sound = {backup.name for backup in good}
        for folder in self._folders():
            if folder.name in names:
                continue
            # A damaged one goes once it is older than all that are kept.
            stamp = datetime.strptime(folder.name[:16], "%Y%m%d-%H%M%SZ").replace(
                tzinfo=oldest.tzinfo
            )
            if folder.name in sound or stamp < oldest:
                shutil.rmtree(folder)
                self._read.pop(folder.name, None)
        named: set[str] = set()
        for folder in self._folders():
            try:
                read_backup(folder)
                named |= {picture.sha256 for picture in read_pictures(folder)}
            except (OSError, ValueError):
                return  # what it needs is not known, so every picture stays
        for file in (self.folder / STORE).glob("*/*"):
            if file.stem not in named:
                file.unlink()

    # What to say

    def _read_problem(self) -> dict[str, str] | None:
        try:
            said = json.loads((self._config / STATUS).read_text("utf-8"))
            return {"at": str(said["at"]), "message": str(said["message"])}
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def _failed(self, message: str) -> None:
        logger.warning("No backup: %s", message)
        self._problem = {"at": format_time(self._clock.now()), "message": message}
        try:
            write_private(self._config / STATUS, json.dumps(self._problem).encode())
        except OSError:  # kept in memory all the same
            logger.warning("The failure of the backup could not be written down")

    def _first_person(self) -> datetime | None:
        try:
            with _opened(self._config / DATABASE) as connection:
                first = connection.execute("SELECT MIN(created_at) FROM users").fetchone()[0]
        except sqlite3.Error:
            return None
        return None if first is None else datetime.fromisoformat(first)

    def _nightly(self, days: int) -> datetime:
        """03:30 by the local calendar, ``days`` from today, so that no clock change skips one."""
        today = self._clock.now().astimezone(self._zone).date()
        return datetime.combine(today + timedelta(days=days), NIGHTLY, self._zone)

    def due(self) -> bool:
        now = self._clock.now()
        if self._tried is not None and now - self._tried < RETRY_AFTER:
            return False
        if self._first_person() is None:
            return False
        latest = self._nightly(0)
        if latest.astimezone(now.tzinfo) > now:
            latest = self._nightly(-1)
        newest = self.good()
        return not newest or newest[0].made_at < latest.astimezone(now.tzinfo)

    def status(self) -> dict[str, Any]:
        now = self._clock.now()
        good = self.good()
        last = good[0] if good else None
        upcoming = self._nightly(0)
        if upcoming.astimezone(now.tzinfo) <= now:
            upcoming = self._nightly(1)
        first = self._first_person()
        attention = ""
        if self._problem is not None:
            attention = "failed"
        elif last is not None and now - last.made_at > OLD_AFTER:
            attention = "old"
        elif last is None and first is not None and now - first > OLD_AFTER:
            attention = "none"
        return {
            "running": self.running,
            "last": None
            if last is None
            else {
                "name": last.name,
                "kind": last.kind,
                "made_at": format_time(last.made_at),
                "bytes": last.bytes,
                "titles": last.counts.get("titles", 0),
                "copies": last.counts.get("copies", 0),
                "pictures": last.picture_count,
            },
            "kept": len(good),
            "damaged": self.damaged(),
            "problem": self._problem,
            "attention": attention,
            "next_at": format_time(upcoming),
            "time_zone": self._zone_name,
        }
