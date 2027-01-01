"""Restore: checked first, the current data kept aside, and everyone signed out."""

import json
import os
import shutil
import sqlite3
import subprocess
import sys
from collections.abc import Iterator
from datetime import UTC
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from bowershelf import backups as module
from bowershelf import restore, running
from bowershelf.backups import Backup, Backups
from bowershelf.config import Settings
from bowershelf.security.sessions import SignedInUser
from bowershelf.writer import Writer
from tests.conftest import PASSPHRASE, Account, FakeClock, FakeVendors, claim, make_client
from tests.records import add, record_body
from tests.test_backups import flip, folder, furnish, old_data, start, take
from tests.test_covers import album_cover, cover_of, vinyl
from tests.test_saved_covers import (
    book,
    book_picture,
    described,
    edition,
    game,
    game_pictures,
    make_app,
    sign_in,
    thing,
)

# For the programs started here, which do not have pytest's import path.
ENV = {**os.environ, "PYTHONPATH": str(Path(module.__file__).parents[1])}


@pytest.fixture(autouse=True)
def no_lock_left(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """A restore keeps its lock until its process ends: here, until the test does."""
    held: list[int] = []
    real = running.hold

    def hold(config_dir: Path, wait: float = 0) -> int:
        handle = real(config_dir, wait)
        held.append(handle)
        return handle

    monkeypatch.setattr(running, "hold", hold)
    yield
    for handle in held:
        os.close(handle)


def release(monkeypatch: pytest.MonkeyPatch) -> None:
    """End the lock of the run before, as the end of its process would."""
    monkeypatch.setattr(running, "hold", lambda config_dir, wait=0: -1)


def everything(config: Path) -> dict[str, str]:
    """A hash of every file, apart from the lock and the backups' status."""
    return {
        path.relative_to(config).as_posix(): module.digest(path)
        for path in sorted(config.rglob("*"))
        if path.is_file() and path.name not in (".running", "bowershelf.db-shm")
    }


def rows(database: Path) -> dict[str, list[tuple[Any, ...]]]:
    connection = sqlite3.connect(database)
    try:
        tables = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            name: connection.execute(f'SELECT * FROM "{name}" ORDER BY 1, 2').fetchall()  # noqa: S608
            for (name,) in tables.fetchall()
            if name not in ("sessions", "meta", "sqlite_sequence")
        }
    finally:
        connection.close()


def pictures(config: Path) -> dict[str, str]:
    return {name: sha for name, sha in everything(config).items() if name.endswith(".jpg")}


def household(client: TestClient, app: FastAPI, settings: Settings) -> Backup:
    furnish(client, app)
    return take(app)


def live_pictures(config: Path) -> dict[str, str]:
    return {
        name: sha
        for name, sha in pictures(config).items()
        if name.startswith(("photos/", "covers/"))
    }


def test_a_round_trip_gives_back_the_same_rows_and_pictures(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    config = settings.config_dir
    backup = household(client, app, settings)
    before_rows, before_pictures = rows(config / "bowershelf.db"), live_pictures(config)
    add(client, record_body("Added Later"))
    shutil.rmtree(config / "photos")
    said = restore.restore(config, "latest", clock)
    assert backup.name in said
    assert "sign in again" in said
    assert rows(config / "bowershelf.db") == before_rows
    assert live_pictures(config) == before_pictures
    (aside,) = config.glob("before-restore-*")
    assert (aside / "bowershelf.db").is_file()
    assert (aside / "covers").is_dir()
    assert not (config / "restore.json").exists()
    assert not (config / ".restore").exists()


def test_everyone_is_signed_out_and_the_old_password_works(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    household(client, app, settings)
    restore.restore(settings.config_dir, "latest", clock)
    again = start(settings.config_dir)
    with make_client(again) as after:
        after.cookies = client.cookies
        assert after.get("/api/v1/home").status_code == 401
        after.cookies.clear()
        body = {"username": "first", "password": PASSPHRASE}
        assert after.post("/api/v1/session", json=body).status_code == 200


def test_a_cursor_from_after_the_backup_starts_again(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    household(client, app, settings)
    add(client, record_body("Added Later"))
    cursor = client.get("/api/v1/sync?limit=500").json()["next"]
    restore.restore(settings.config_dir, "latest", clock)
    again = start(settings.config_dir)
    with make_client(again) as after:
        body = {"username": "first", "password": PASSPHRASE}
        assert after.post("/api/v1/session", json=body).status_code == 200
        assert after.get(f"/api/v1/sync?since={cursor}").status_code == 410
        # Also once the numbers have passed the cursor's.
        for number in range(5):
            add(after, record_body(f"Newer {number}"))
        assert after.get(f"/api/v1/sync?since={cursor}").status_code == 410


def test_it_is_refused_while_the_server_runs(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    household(client, app, settings)
    holder = subprocess.Popen(  # noqa: S603 - this interpreter, and fixed code
        [
            sys.executable,
            "-c",
            "import sys, time; from pathlib import Path; from bowershelf import running;"
            " running.hold(Path(sys.argv[1])); print(flush=True); time.sleep(60)",
            str(settings.config_dir),
        ],
        stdout=subprocess.PIPE,
        env=ENV,
    )
    try:
        assert holder.stdout is not None
        assert holder.stdout.readline() == b"\n"
        with pytest.raises(restore.Refused, match="still running. Stop it first"):
            restore.restore(settings.config_dir, "latest", clock)
    finally:
        holder.kill()
        holder.wait()
    assert not list(settings.config_dir.glob("before-restore-*"))


def break_database(config: Path, backup: Path) -> None:
    flip(backup / "bowershelf.db")


def break_manifest(config: Path, backup: Path) -> None:
    (backup / "manifest.json").write_text("not this")


def break_list(config: Path, backup: Path) -> None:
    (backup / "pictures.json").write_text("[]")


def break_picture(config: Path, backup: Path) -> None:
    flip(sorted((config / "backups" / "pictures").glob("*/*"))[0])


def lose_picture(config: Path, backup: Path) -> None:
    sorted((config / "backups" / "pictures").glob("*/*"))[0].unlink()


@pytest.mark.parametrize(
    "damage", [break_database, break_manifest, break_list, break_picture, lose_picture]
)
@pytest.mark.parametrize("which", ["latest", "name"])
def test_a_damaged_backup_is_refused_and_nothing_changes(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    clock: FakeClock,
    damage: Any,
    which: str,
) -> None:
    config = settings.config_dir
    backup = household(client, app, settings)
    damage(config, folder(settings, backup))
    before = everything(config)
    with pytest.raises(restore.Refused):
        restore.restore(config, backup.name if which == "name" else which, clock)
    assert everything(config) == before


def test_a_damaged_one_names_the_newest_good_one(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    older = household(client, app, settings)
    clock.advance(days=1)
    newer = take(app)
    flip(folder(settings, newer) / "bowershelf.db")
    with pytest.raises(restore.Refused, match=f"The newest good one is {older.name}"):
        restore.restore(settings.config_dir, "latest", clock)


def test_names_that_are_not_backups_are_refused(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    household(client, app, settings)
    for which in ("nothing", "..", "../photos", "before-upgrade"):
        with pytest.raises(restore.Refused):
            restore.restore(settings.config_dir, which, clock)


def test_too_little_room_is_refused(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    household(client, app, settings)
    before = everything(settings.config_dir)
    real = shutil.disk_usage
    monkeypatch.setattr(shutil, "disk_usage", lambda path: real(path)._replace(free=1000))
    with pytest.raises(restore.Refused, match="not enough room"):
        restore.restore(settings.config_dir, "latest", clock)
    assert everything(settings.config_dir) == before


class Killed(BaseException):
    pass


@pytest.mark.parametrize("renames", range(1, 7))
def test_killed_after_each_rename_it_finishes_when_run_again(
    client: TestClient,
    app: FastAPI,
    settings: Settings,
    account: Account,
    clock: FakeClock,
    monkeypatch: pytest.MonkeyPatch,
    renames: int,
) -> None:
    config = settings.config_dir
    household(client, app, settings)
    wanted_rows, wanted = rows(config / "bowershelf.db"), live_pictures(config)
    add(client, record_body("Added Later"))
    old_rows = rows(config / "bowershelf.db")
    # A log left open, so that there are up to five things to move aside.
    holder = sqlite3.connect(config / "bowershelf.db")
    holder.execute("SELECT 1 FROM titles").fetchall()
    real, done = Path.rename, [0]

    def rename(self: Path, target: Path) -> Path:
        moved = real(self, target)
        if self.parent == config or self.parent.name == ".restore":
            done[0] += 1
            if done[0] == renames:
                raise Killed
        return moved

    monkeypatch.setattr(Path, "rename", rename)
    try:
        restore.restore(config, "latest", clock)
    except Killed:
        assert restore.unfinished(config)
        monkeypatch.setattr(Path, "rename", real)
        release(monkeypatch)
        restore.restore(config, "latest", clock)
    finally:
        holder.close()
    assert not restore.unfinished(config)
    assert rows(config / "bowershelf.db") == wanted_rows
    assert live_pictures(config) == wanted
    (aside,) = config.glob("before-restore-*")
    assert rows(aside / "bowershelf.db") == old_rows


def test_into_an_emptied_folder_with_only_the_backups(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    config = settings.config_dir
    household(client, app, settings)
    wanted_rows, wanted = rows(config / "bowershelf.db"), live_pictures(config)
    for path in config.iterdir():
        if path.name != "backups":
            shutil.rmtree(path) if path.is_dir() else path.unlink()
    restore.restore(config, "latest", clock)
    assert rows(config / "bowershelf.db") == wanted_rows
    assert live_pictures(config) == wanted


@pytest.mark.parametrize("schema", [5, 6, 7, 8, 10])
def test_a_backup_from_before_an_upgrade_opens_again(
    tmp_path: Path, clock: FakeClock, schema: int
) -> None:
    old_data(tmp_path, schema)
    start(tmp_path)
    said = restore.restore(tmp_path, "before-upgrade", clock)
    assert "1 titles" in said
    with sqlite3.connect(tmp_path / "bowershelf.db") as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == schema
    app = start(tmp_path)
    with app.state.database.read() as connection:
        assert connection.execute("SELECT name FROM titles").fetchone()[0] == "Album One"


def test_the_commands(
    client: TestClient, app: FastAPI, settings: Settings, account: Account
) -> None:
    backup = household(client, app, settings)

    def command(*arguments: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603 - this interpreter and fixed words
            [sys.executable, "-m", "bowershelf", "--config-dir", str(settings.config_dir)]
            + list(arguments),
            capture_output=True,
            text=True,
            timeout=60,
            env=ENV,
        )

    listed = command("backups")
    assert listed.returncode == 0, listed.stderr
    assert backup.name in listed.stdout
    assert "1 titles  4 pictures" in listed.stdout
    refused = command("restore", "nothing")
    assert refused.returncode == 1
    assert refused.stderr.strip().endswith("Nothing was changed.")
    (settings.config_dir / "restore.json").write_text(json.dumps({"aside": "a", "names": []}))
    server = command()
    assert server.returncode == 1
    assert "A restore was not finished. Run it again" in server.stderr
    (settings.config_dir / "restore.json").unlink()
    restored = command("restore", "latest")
    assert restored.returncode == 0, restored.stderr
    assert "Restored" in restored.stdout
    assert Backups(settings.config_dir, FakeClock(), UTC, "UTC").good()


def test_saved_covers_come_back(tmp_path: Path, clock: FakeClock, vendors: FakeVendors) -> None:
    keys = {"BOWERSHELF_BGG_TOKEN": "invented"}
    settings = Settings(config_dir=tmp_path, lookup_keys=keys, store_covers=("openlibrary", "bgg"))
    app = make_app(settings, clock, vendors)
    edition(vendors)
    book_picture(vendors)
    described(vendors, thing())
    game_pictures(vendors)
    album_cover(vendors)
    with make_client(app) as client:
        claim(client, app)
        made = [book(client), game(client), vinyl(client, 2), game(client, 13, "Refused")]
        while app.state.covers.step():
            pass
        refused = made.pop()
        removed = cover_of(client, refused)["id"]
        assert client.delete(f"/api/v1/covers/{removed}").status_code == 204
        covers_made = [cover_of(client, title) for title in made]
        wanted = live_pictures(tmp_path)
        clock.advance(seconds=1)
        app.state.backups.take("asked")
    assert [cover["source"] for cover in covers_made] == ["openlibrary", "bgg", "coverartarchive"]
    assert [cover["album"] for cover in covers_made] == [False, False, True]
    for path in (tmp_path / "covers").rglob("*.jpg"):
        path.unlink()
    with sqlite3.connect(tmp_path / "bowershelf.db") as connection:
        connection.execute("DELETE FROM cover_refusals")
    restore.restore(tmp_path, "latest", clock)
    assert live_pictures(tmp_path) == wanted
    app = make_app(settings, clock, vendors)
    with make_client(app) as client:
        sign_in(client)
        assert [cover_of(client, title) for title in made] == covers_made
        for cover in covers_made:
            assert client.get(f"/api/v1/covers/{cover['id']}").status_code == 200
        assert cover_of(client, refused) is None
        assert not app.state.covers.step()


def test_app_keys_do_not_come_back(
    client: TestClient, app: FastAPI, settings: Settings, account: Account, clock: FakeClock
) -> None:
    """A key revoked since the backup must not work again. What it recorded stays."""
    title = add(client, record_body("Board", category="board_game", details={}, barcodes=[]))
    body = {"name": "Tiebreaker", "permissions": ["read", "record"]}
    made = client.post("/api/v1/keys", json=body).json()
    maker = SignedInUser(account.user_id, "first", "First", False, 1, "")
    with app.state.database.write() as connection:
        writer = Writer(connection, maker, clock.now(), app.state.registry, app="Tiebreaker")
        play = {**writer.fresh(str(uuid4())), "title_id": title["id"], "app": writer.app}
        writer.create("play", {**play, "played_on": "2026-01-01", "user_ids": [account.user_id]})
    take(app)
    assert client.delete(f"/api/v1/keys/{made['id']}").status_code == 204
    said = restore.restore(settings.config_dir, "latest", clock)
    assert "every app needs a new key" in said
    again = start(settings.config_dir)
    with TestClient(again) as program:
        bearer = {"Authorization": f"Bearer {made['key']}"}
        assert program.get("/api/v1/app/people", headers=bearer).status_code == 401
    with again.state.database.read() as connection:
        assert connection.execute("SELECT COUNT(*) FROM app_keys").fetchone()[0] == 0
        assert [row[0] for row in connection.execute("SELECT app FROM plays")] == ["Tiebreaker"]
