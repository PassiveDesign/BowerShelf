"""Backups: complete, checked, 14 kept, and taken before any upgrade."""

import errno
import json
import shutil
import sqlite3
import threading
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import backups as module
from bowershelf import bin as deleted_things
from bowershelf.api.catalogue import NewTitle, write_title
from bowershelf.app import create_app
from bowershelf.backups import Backup, BackupError, Backups, verify
from bowershelf.config import Settings
from bowershelf.db import Database
from bowershelf.migrate import MIGRATIONS, migrate
from bowershelf.photos import PhotoStore, process
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import Account, FakeClock, cheap_hasher, claim, make_client
from tests.records import add, copy, record_body
from tests.test_photos import picture, upload

AT = "2026-01-01T00:00:00Z"


def take(app: FastAPI, kind: str = "asked") -> Backup:
    made: Backup = app.state.backups.take(kind)
    return made


def furnish(client: TestClient, app: FastAPI) -> dict[str, Any]:
    """One title with a copy, a photo of it and a stored cover."""
    title = add(client, record_body("Album One"))
    photo = upload(client, title["copies"][0]["id"], picture()).json()
    cover_id = str(uuid4())
    app.state.covers.files.write(cover_id, process(picture(colour=(30, 30, 220))))
    with app.state.database.write() as connection:
        connection.execute(
            "INSERT INTO covers (id, title_id, source, ref, width, height, created_at, updated_at)"
            " VALUES (?, ?, 'coverart', '1', 60, 40, ?, ?)",
            (cover_id, title["id"], AT, AT),
        )
    return {"title": title, "photo": photo, "cover": cover_id}


def folder(settings: Settings, backup: Backup) -> Path:
    return settings.config_dir / "backups" / backup.name


def store(settings: Settings) -> list[Path]:
    return sorted((settings.config_dir / "backups" / "pictures").glob("*/*"))


def live_files(settings: Settings) -> list[Path]:
    root = settings.config_dir
    return sorted([*root.glob("photos/*/*.jpg"), *root.glob("covers/*/*.jpg")])


def names(app: FastAPI) -> list[str]:
    return [backup.name for backup in app.state.backups.good()]


def flip(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 0xFF
    path.write_bytes(data)


def test_a_backup_holds_every_row_and_picture(
    client: TestClient, app: FastAPI, settings: Settings, account: Account
) -> None:
    furnish(client, app)
    made = take(app)
    with app.state.database.read() as connection:
        tables = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        rows = {
            name: connection.execute(f'SELECT * FROM "{name}"').fetchall()  # noqa: S608
            for (name,) in tables
        }
    assert made.counts == {name: len(found) for name, found in rows.items()}
    assert made.counts["titles"] == 1
    with sqlite3.connect(folder(settings, made) / "bowershelf.db") as held:
        for name, found in rows.items():
            copied = held.execute(f'SELECT * FROM "{name}"').fetchall()  # noqa: S608
            assert copied == [tuple(row) for row in found]

    listed = json.loads((folder(settings, made) / "pictures.json").read_text())
    assert [item["path"] for item in listed] == sorted(
        path.relative_to(settings.config_dir).as_posix() for path in live_files(settings)
    )
    assert made.picture_count == 4
    for item in listed:
        held_file = module.stored(settings.config_dir / "backups" / "pictures", item["sha256"])
        assert held_file.read_bytes() == (settings.config_dir / item["path"]).read_bytes()
        assert module.digest(held_file) == item["sha256"]
    verify(folder(settings, made), made)

    backups = settings.config_dir / "backups"
    for path in [backups, *backups.rglob("*")]:
        assert path.stat().st_mode & 0o777 == (0o700 if path.is_dir() else 0o600), path
    assert "restore latest" in (backups / "README.txt").read_text()


def test_a_backup_taken_while_additions_are_written_is_consistent(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    user = SignedInUser(account.user_id, "first", "First", True, 1, "")
    registry = app.state.registry
    enough = threading.Event()
    added: list[int] = []

    def adding() -> None:
        while not enough.is_set():
            with app.state.database.write() as connection:
                writer = Writer(connection, user, clock.now(), registry)
                body = record_body(f"Album {len(added)}", copies=[copy()])
                write_title(writer, registry, NewTitle.model_validate(body), "AUD")
            added.append(1)

    thread = threading.Thread(target=adding)
    thread.start()
    try:
        made = []
        for _ in range(10):
            before = len(added)
            while len(added) == before and thread.is_alive():
                thread.join(0.005)
            made.append(take(app))
    finally:
        enough.set()
        thread.join()
    for backup in made:
        with sqlite3.connect(folder(settings, backup) / "bowershelf.db") as held:
            lonely = held.execute(
                "SELECT COUNT(*) FROM titles t WHERE"
                " (SELECT COUNT(*) FROM copies c WHERE c.title_id = t.id) <> 1"
            ).fetchone()[0]
            changes = held.execute("SELECT COUNT(*) FROM changes WHERE entity_type <> 'user'")
            history = held.execute("SELECT COUNT(*) FROM history WHERE entity_type <> 'user'")
            assert lonely == 0
            assert changes.fetchone()[0] == history.fetchone()[0]
    assert made[-1].counts["titles"] > made[0].counts["titles"]


def test_an_unchanged_picture_is_stored_once(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    furnish(client, app)
    take(app)
    before = {path: path.stat().st_mtime_ns for path in store(settings)}
    clock.advance(days=1)
    take(app)
    assert {path: path.stat().st_mtime_ns for path in store(settings)} == before
    assert len(before) == 4
    assert len(names(app)) == 2


@pytest.mark.parametrize("kind", ["asked", "upgrade"])
@pytest.mark.parametrize("damage", ["flipped", "shortened"])
def test_a_damaged_stored_picture_is_repaired(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    clock: FakeClock,
    damage: str,
    kind: str,
) -> None:
    furnish(client, app)
    older = take(app)
    victim = store(settings)[0]
    if damage == "flipped":
        flip(victim)
    else:
        victim.write_bytes(victim.read_bytes()[:-5])
    with pytest.raises(BackupError):
        verify(folder(settings, older), older)
    clock.advance(days=1)
    newer = take(app, kind)
    assert module.digest(victim) == victim.stem
    for backup in (older, newer):
        verify(folder(settings, backup), backup)


def test_the_fifteenth_backup_removes_the_oldest(
    client: TestClient, app: FastAPI, account: Account, clock: FakeClock
) -> None:
    made = []
    for turn in range(15):
        clock.advance(days=turn % 2)  # some in the same second
        made.append(take(app).name)
    assert names(app) == made[:0:-1]
    assert not (app.state.backups.folder / made[0]).exists()


def test_an_unfinished_one_never_counts(
    client: TestClient, app: FastAPI, settings: Settings, account: Account
) -> None:
    good = take(app)
    left = settings.config_dir / "backups" / ".making-abc"
    shutil.copytree(folder(settings, good), left)
    (settings.config_dir / ".backup-abc").write_bytes(b"left")
    assert names(app) == [good.name]
    assert app.state.backups.damaged() == []
    take(app)
    assert not left.exists()
    assert not (settings.config_dir / ".backup-abc").exists()


def test_a_damaged_one_never_pushes_out_a_good_one(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    made = []
    for _ in range(14):
        clock.advance(days=1)
        made.append(take(app))
    flip(folder(settings, made[-1]) / "bowershelf.db")
    clock.advance(days=1)
    take(app)
    assert folder(settings, made[0]).exists()  # 14 good ones are still there
    assert folder(settings, made[-1]).exists()
    # Older than every one that is kept, a damaged one goes.
    flip(folder(settings, made[0]) / "bowershelf.db")
    clock.advance(days=1)
    take(app)
    clock.advance(days=1)
    take(app)
    assert not folder(settings, made[0]).exists()


def test_a_missing_picture_fails_and_names_the_title(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    made = furnish(client, app)
    good = take(app)
    photos = PhotoStore(settings.config_dir / "photos")
    lost = photos.path(made["photo"]["id"], "large")
    held = lost.read_bytes()
    lost.unlink()
    clock.advance(days=1)
    with pytest.raises(BackupError, match="A photo of Album One is missing on the server"):
        take(app)
    lost.write_bytes(held)
    PhotoStore(settings.config_dir / "covers").path(made["cover"], "small").unlink()
    with pytest.raises(
        BackupError, match="Open Album One and choose Look for the cover again or Remove this cover"
    ):
        take(app)
    assert names(app) == [good.name]
    assert not list((settings.config_dir / "backups").glob(".making-*"))


def test_a_missing_cover_at_an_upgrade_says_what_the_old_version_can_do(
    client: TestClient, app: FastAPI, settings: Settings, account: Account
) -> None:
    made = furnish(client, app)
    PhotoStore(settings.config_dir / "covers").path(made["cover"], "small").unlink()
    with pytest.raises(BackupError) as refused:
        take(app, "upgrade")
    assert str(refused.value) == (
        "A cover of Album One is missing on the server. Start the version you had before, "
        "edit Album One, clear its Discogs ID, Scryfall ID, Open Library ID or BoardGameGeek ID "
        "and save. "
        "Then start this version again. You can type the ID back afterwards"
    )
    assert app.state.backups.good() == []


def test_a_missing_picture_in_the_bin_is_noted(
    client: TestClient, app: FastAPI, settings: Settings, account: Account
) -> None:
    made = furnish(client, app)
    photo = made["photo"]["id"]
    assert client.delete(f"/api/v1/photos/{photo}?version=1").status_code == 204
    PhotoStore(settings.config_dir / "photos").path(photo, "large").unlink()
    backup = take(app)
    manifest = json.loads((folder(settings, backup) / "manifest.json").read_text())
    assert manifest["gone"] == [f"photos/{photo[:2]}/{photo}.jpg"]
    assert backup.picture_count == 3
    verify(folder(settings, backup), backup)


def test_too_little_room_is_refused_first(
    client: TestClient,
    app: FastAPI,
    account: Account,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    good = take(app)
    real = shutil.disk_usage
    monkeypatch.setattr(shutil, "disk_usage", lambda path: real(path)._replace(free=300_000_000))
    monkeypatch.setattr(module, "SPARE", 1_200_000_000)
    clock.advance(days=1)
    with pytest.raises(BackupError, match=r"needs 1\.2 GB and 300\.0 MB is free"):
        take(app)
    assert names(app) == [good.name]
    add(client, record_body("Still Works"))
    assert "not enough room" in app.state.backups.status()["problem"]["message"]


def test_a_log_file_that_goes_while_room_is_measured(
    client: TestClient, app: FastAPI, account: Account, monkeypatch: pytest.MonkeyPatch
) -> None:
    # SQLite removes the -wal file when its last connection closes, at any moment.
    exists, stat = Path.exists, Path.stat

    def gone(path: Path, **how: Any) -> Any:
        if path.name.endswith("-wal"):
            raise FileNotFoundError(path)
        return stat(path, **how)

    monkeypatch.setattr(
        Path, "exists", lambda path, **how: path.name.endswith("-wal") or exists(path, **how)
    )
    monkeypatch.setattr(Path, "stat", gone)
    assert take(app).name


@pytest.mark.parametrize(
    ("name", "error"),
    [
        ("copy_private", OSError(errno.ENOSPC, "No space left on device")),
        ("copy_database", sqlite3.OperationalError("database or disk is full")),
    ],
)
def test_a_disk_that_fills_up_half_way(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    name: str,
    error: Exception,
) -> None:
    good = take(app)

    def full(*_: object) -> None:
        raise error

    monkeypatch.setattr(module, name, full)
    furnish(client, app)
    clock.advance(days=1)
    with pytest.raises(BackupError, match="not enough room"):
        take(app)
    assert names(app) == [good.name]
    assert not list((settings.config_dir / "backups").glob(".making-*"))
    assert not list(settings.config_dir.glob(".backup-*"))
    add(client, record_body("Still Works"))


def test_pictures_nobody_names_are_removed(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    furnish(client, app)
    take(app)
    stray = settings.config_dir / "backups" / "pictures" / "00" / ("0" * 64 + ".jpg")
    stray.parent.mkdir(exist_ok=True)
    stray.write_bytes(b"nobody")
    clock.advance(days=1)
    take(app)
    assert not stray.exists()
    assert len(store(settings)) == 4


def test_an_unreadable_manifest_stops_removal(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    take(app)
    clock.advance(days=1)
    unreadable = take(app)
    (folder(settings, unreadable) / "manifest.json").write_text("not this")
    stray = settings.config_dir / "backups" / "pictures" / "00" / ("0" * 64 + ".jpg")
    stray.parent.mkdir(exist_ok=True)
    stray.write_bytes(b"perhaps somebody's")
    clock.advance(days=1)
    take(app)
    assert stray.exists()
    assert folder(settings, unreadable).exists()
    assert app.state.backups.damaged() == [unreadable.name]


def old_data(config: Path, schema: int) -> Path:
    """A database of an earlier version with a person and a title in it."""
    scripts = config / "scripts"
    scripts.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql"))[:schema]:
        shutil.copy(path, scripts)
    database = config / "bowershelf.db"
    assert migrate(database, scripts) == schema
    with Database(database).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', 'x', ?, ?)",
            (AT, AT),
        )
        connection.execute(
            "INSERT INTO titles (id, category, name, details, details_version, created_at,"
            " updated_at) VALUES ('t', 'vinyl', 'Album One', '{}', 1, ?, ?)",
            (AT, AT),
        )
    shutil.rmtree(scripts)
    return database


def version(database: Path) -> int:
    with sqlite3.connect(database) as connection:
        return int(connection.execute("PRAGMA user_version").fetchone()[0])


def start(config: Path) -> FastAPI:
    return create_app(Settings(config_dir=config), hasher=cheap_hasher(), background=False)


@pytest.mark.parametrize("schema", [4, 5, 6, 7, 8, 10])
def test_an_upgrade_is_backed_up_first(tmp_path: Path, schema: int) -> None:
    database = old_data(tmp_path, schema)
    app = start(tmp_path)
    assert version(database) == len(list(MIGRATIONS.glob("*.sql")))
    (made,) = app.state.backups.good()
    assert (made.kind, made.schema) == ("upgrade", schema)
    assert (made.counts["titles"], made.counts["users"]) == (1, 1)
    assert version(tmp_path / "backups" / made.name / "bowershelf.db") == schema
    verify(tmp_path / "backups" / made.name, made)


@pytest.mark.parametrize("schema", [4, 5, 6, 7, 8, 10])
def test_a_failed_backup_stops_the_upgrade(
    tmp_path: Path, schema: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    database = old_data(tmp_path, schema)
    before = database.read_bytes()

    def broken(*_: object) -> None:
        raise OSError(errno.EROFS, "Read-only file system")

    monkeypatch.setattr(module, "copy_database", broken)
    with pytest.raises(BackupError, match="cannot be written"):
        start(tmp_path)
    assert database.read_bytes() == before
    assert version(database) == schema


def test_a_new_database_needs_none(app: FastAPI, settings: Settings) -> None:
    assert app.state.backups.good() == []
    assert not (settings.config_dir / "backups").exists()


def nobody_yet(config: Path) -> None:
    migrate(config / "bowershelf.db")


def a_person(config: Path, since: datetime) -> None:
    nobody_yet(config)
    at = since.strftime("%Y-%m-%dT%H:%M:%SZ")
    with Database(config / "bowershelf.db").write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', 'x', ?, ?)",
            (at, at),
        )


@pytest.mark.parametrize(
    ("zone", "day"),
    [
        ("UTC", "2026-06-10"),
        ("Australia/Sydney", "2026-06-10"),
        ("Australia/Sydney", "2026-04-05"),  # the clocks go back
        ("Australia/Sydney", "2026-10-04"),  # and forward
        ("Europe/London", "2026-03-29"),
        ("Europe/London", "2026-10-25"),
    ],
)
def test_due(tmp_path: Path, zone: str, day: str) -> None:
    clock = FakeClock()
    local = ZoneInfo(zone)
    night = datetime.combine(datetime.fromisoformat(day).date(), time(3, 30), local)
    night = night.astimezone(UTC)
    a_person(tmp_path, night - timedelta(days=30))
    backups = Backups(tmp_path, clock, local, zone)

    clock.moment = night - timedelta(days=1) + timedelta(hours=2)
    assert backups.due()  # none yet
    backups.take("nightly")
    assert not backups.due()
    clock.moment = night - timedelta(minutes=1)
    assert not backups.due()
    clock.moment = night + timedelta(minutes=1)
    assert backups.due()
    backups.take("nightly")
    clock.moment = night + timedelta(hours=12)
    assert not backups.due()
    # A night that was missed, and one that was missed by days.
    clock.moment = night + timedelta(days=4)
    assert backups.due()


def test_due_waits_an_hour_after_a_failure_and_needs_a_person(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    clock = FakeClock()
    nobody_yet(tmp_path)
    backups = Backups(tmp_path, clock, UTC, "UTC")
    assert not backups.due()
    with Database(tmp_path / "bowershelf.db").write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', 'x', ?, ?)",
            (AT, AT),
        )

    def broken(*_: object) -> None:
        raise OSError("no")

    monkeypatch.setattr(module, "copy_database", broken)
    with pytest.raises(BackupError, match="The log says why"):
        backups.take("nightly")
    clock.advance(minutes=59)
    assert not backups.due()
    clock.advance(minutes=2)
    assert backups.due()


def test_status_words(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    status = app.state.backups.status
    clock.advance(days=30)
    assert status()["attention"] == ""  # nobody has an account yet
    claim(client, app)
    assert (status()["attention"], status()["last"]) == ("", None)
    clock.advance(hours=49)
    assert status()["attention"] == "none"
    take(app)
    assert status()["attention"] == ""
    assert status()["last"]["titles"] == 0
    assert status()["next_at"] > AT
    clock.advance(hours=49)
    assert status()["attention"] == "old"

    def broken(*_: object) -> None:
        raise OSError("no")

    monkeypatch.setattr(module, "copy_database", broken)
    with pytest.raises(BackupError):
        take(app)
    assert status()["attention"] == "failed"
    # Kept over a restart, and cleared by the next good one.
    again = Backups(settings.config_dir, clock, UTC, "UTC")
    assert again.status()["problem"] == status()["problem"]
    monkeypatch.undo()
    take(app)
    assert (status()["attention"], status()["problem"]) == ("", None)


def test_the_routes_need_sign_in_and_the_header(app: FastAPI, settings: Settings) -> None:
    with make_client(app) as client, TestClient(app) as stranger:
        assert stranger.get("/api/v1/backups").status_code == 401
        assert stranger.post("/api/v1/backups").status_code == 403
        claim(client, app)
        assert client.post("/api/v1/backups", headers={"X-BowerShelf-CSRF": "x"}).status_code == 403
        app.state.backups._lock.acquire()
        busy = client.post("/api/v1/backups")
        assert (busy.status_code, busy.json()["detail"]["code"]) == (409, "backup_running")
        assert client.get("/api/v1/backups").json()["running"] is True
        app.state.backups._lock.release()
        assert client.post("/api/v1/backups").status_code == 202
        app.state.backups._thread.join()
        said = client.get("/api/v1/backups").json()
        assert (said["running"], said["kept"], said["last"]["kind"]) == (False, 1, "asked")


def test_a_purge_leaves_the_backup_whole(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    made = furnish(client, app)
    older = take(app)
    title = made["title"]["id"]
    assert client.delete(f"/api/v1/titles/{title}?version=1").status_code == 204
    clock.advance(days=31)
    deleted_things.purge(app.state.database, app.state.photos, app.state.covers.files, clock.now())
    newer = take(app)
    assert newer.picture_count == 0
    verify(folder(settings, older), older)
