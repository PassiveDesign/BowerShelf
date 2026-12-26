import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bowershelf.db import Database, sqlite_has_wal_fix
from bowershelf.migrate import MIGRATIONS, MigrationError, migrate


def schema(path: Path) -> tuple[int, list[str]]:
    connection = sqlite3.connect(path)
    try:
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        rows = connection.execute("SELECT sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY 1")
        return version, [row[0] for row in rows]
    finally:
        connection.close()


def test_fresh_migrate_then_nothing_changes(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    latest = migrate(path)
    first = schema(path)
    assert first[0] == latest
    assert any("CREATE TABLE changes" in sql for sql in first[1])
    with Database(path).read() as connection:
        feed_id = connection.execute("SELECT value FROM meta WHERE key='feed_id'").fetchone()[0]
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert migrate(path) == latest
    assert schema(path) == first
    with Database(path).read() as connection:
        again = connection.execute("SELECT value FROM meta WHERE key='feed_id'").fetchone()[0]
    assert again == feed_id
    assert len(feed_id) == 32


def test_failing_migration_changes_nothing(tmp_path: Path) -> None:
    directory = tmp_path / "migrations"
    shutil.copytree(MIGRATIONS, directory)
    path = tmp_path / "a.db"
    latest = migrate(path, directory)
    before = schema(path)
    bad = directory / f"{latest + 1:04d}_bad.sql"
    bad.write_text("CREATE TABLE extra (id INTEGER);\nINSERT INTO missing VALUES (1);\n")
    with pytest.raises(sqlite3.Error):
        migrate(path, directory)
    assert schema(path) == before


def test_newer_database_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "a.db"
    latest = migrate(path)
    connection = sqlite3.connect(path)
    connection.execute(f"PRAGMA user_version = {latest + 1}")
    connection.close()
    with pytest.raises(MigrationError, match="newer"):
        migrate(path)


@pytest.mark.parametrize(
    "names",
    [["0001_a.sql", "0003_c.sql"], ["0001_a.sql", "0001_b.sql"], ["1_a.sql"]],
)
def test_bad_numbering_is_refused(tmp_path: Path, names: list[str]) -> None:
    for name in names:
        (tmp_path / name).write_text("SELECT 1;")
    with pytest.raises(MigrationError):
        migrate(tmp_path / "a.db", tmp_path)


def test_write_commits_and_rolls_back(tmp_path: Path) -> None:
    database = Database(tmp_path / "a.db")
    with database.write() as connection:
        connection.execute("CREATE TABLE t (x INTEGER)")
        connection.execute("INSERT INTO t VALUES (1)")
    with pytest.raises(RuntimeError), database.write() as connection:
        connection.execute("INSERT INTO t VALUES (2)")
        raise RuntimeError("stop")
    with database.read() as connection:
        assert [row[0] for row in connection.execute("SELECT x FROM t")] == [1]


@pytest.mark.parametrize(
    ("version", "fixed"),
    [
        ((3, 46, 1), False),
        ((3, 51, 2), False),
        ((3, 50, 6), False),
        ((3, 44, 5), False),
        ((3, 44, 6), True),
        ((3, 50, 7), True),
        ((3, 51, 3), True),
        ((3, 54, 1), True),
    ],
)
def test_sqlite_has_wal_fix(version: tuple[int, int, int], fixed: bool) -> None:
    assert sqlite_has_wal_fix(version) is fixed


def test_health_reports_an_unreadable_database(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: Database) -> None:
        raise sqlite3.OperationalError("gone")

    monkeypatch.setattr(Database, "read", broken)
    assert client.get("/api/health").status_code == 503


_AT = "2026-01-01T00:00:00Z"
_LATER = "2026-01-02T00:00:00Z"


def test_data_from_the_first_version_is_grouped_and_kept(tmp_path: Path) -> None:
    first = tmp_path / "first"
    first.mkdir()
    shutil.copy(MIGRATIONS / "0001_initial.sql", first)
    path = tmp_path / "a.db"
    assert migrate(path, first) == 1
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', 'x', ?, ?)",
            (_AT, _AT),
        )
        for title_id, deleted in (("live", None), ("gone", _LATER)):
            connection.execute(
                "INSERT INTO titles (id, category, name, details, details_version,"
                " created_at, updated_at, deleted_at) VALUES (?, 'c', 'n', '{}', 1, ?, ?, ?)",
                (title_id, _AT, _AT, deleted),
            )
        for copy_id, title_id, deleted in (
            ("kept", "live", None),
            ("alone", "live", _LATER),
            ("with-title-1", "gone", _LATER),
            ("with-title-2", "gone", _LATER),
            ("before-title", "gone", _AT),
        ):
            connection.execute(
                "INSERT INTO copies (id, title_id, quantity, details, details_version,"
                " created_at, updated_at, deleted_at) VALUES (?, ?, 1, '{}', 1, ?, ?, ?)",
                (copy_id, title_id, _AT, _AT, deleted),
            )
        connection.execute(
            "INSERT INTO locations (id, name, created_at, updated_at, deleted_at)"
            " VALUES ('l', 'Shelf', ?, ?, ?)",
            (_AT, _AT, _LATER),
        )
        connection.execute(
            "INSERT INTO history (at, user_id, entity_type, entity_id, version, action, fields)"
            " VALUES (?, 'u', 'title', 'live', 1, 'create', '{}')",
            (_AT,),
        )
        history = [tuple(row) for row in connection.execute("SELECT * FROM history")]

    assert migrate(path) >= 2
    with Database(path).read() as connection:
        groups = {
            row[0]: row[1]
            for table in ("titles", "copies", "locations")
            for row in connection.execute(f"SELECT id, deletion_id FROM {table}")  # noqa: S608
        }
        assert [tuple(row) for row in connection.execute("SELECT * FROM history")] == history
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert groups["live"] is None and groups["kept"] is None
    assert groups["gone"] == groups["with-title-1"] == groups["with-title-2"]
    separate = {groups[key] for key in ("gone", "alone", "before-title", "l")}
    assert len(separate) == 4 and None not in separate


def test_data_from_the_lookup_version_is_unchanged(tmp_path: Path) -> None:
    third = tmp_path / "third"
    third.mkdir()
    for name in ("0001_initial.sql", "0002_web_app.sql", "0003_lookups.sql"):
        shutil.copy(MIGRATIONS / name, third)
    path = tmp_path / "a.db"
    assert migrate(path, third) == 3
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', 'x', ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO titles (id, category, name, details, details_version,"
            " created_at, updated_at) VALUES ('t', 'c', 'n', '{}', 1, ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO copies (id, title_id, quantity, details, details_version,"
            " created_at, updated_at) VALUES ('c', 't', 1, '{}', 1, ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO history (at, user_id, entity_type, entity_id, version, action, fields)"
            " VALUES (?, 'u', 'title', 't', 1, 'create', '{}')",
            (_AT,),
        )

    def contents(connection: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in sorted(row[0] for row in names.fetchall())
            if table != "schema_migrations"
        }

    with Database(path).read() as connection:
        before = contents(connection)
    assert migrate(path) >= 4
    with Database(path).read() as connection:
        after = contents(connection)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert {table: after[table] for table in before} == before
    assert after["scans"] == [] and after["duplicates"] == []


def test_data_from_the_web_app_version_is_unchanged(tmp_path: Path) -> None:
    second = tmp_path / "second"
    second.mkdir()
    for name in ("0001_initial.sql", "0002_web_app.sql"):
        shutil.copy(MIGRATIONS / name, second)
    path = tmp_path / "a.db"
    assert migrate(path, second) == 2
    tables = ("users", "titles", "copies", "photos", "history")
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', 'x', ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO titles (id, category, name, details, details_version,"
            " created_at, updated_at) VALUES ('t', 'c', 'n', '{}', 1, ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO copies (id, title_id, quantity, details, details_version,"
            " created_at, updated_at) VALUES ('c', 't', 1, '{}', 1, ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO photos (id, copy_id, width, height, created_at, updated_at)"
            " VALUES ('p', 'c', 2, 3, ?, ?)",
            (_AT, _AT),
        )
        connection.execute(
            "INSERT INTO history (at, user_id, entity_type, entity_id, version, action, fields)"
            " VALUES (?, 'u', 'title', 't', 1, 'create', '{}')",
            (_AT,),
        )

    def contents(connection: sqlite3.Connection) -> list[list[tuple[object, ...]]]:
        return [
            [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in tables
        ]

    with Database(path).read() as connection:
        before = contents(connection)
    assert migrate(path) >= 3
    with Database(path).read() as connection:
        assert contents(connection) == before
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
