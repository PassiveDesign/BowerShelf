import shutil
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from bowershelf import duplicates, memory, search
from bowershelf.app import create_app
from bowershelf.categories.registry import MODULES, load_registry
from bowershelf.config import Settings
from bowershelf.db import Database, sqlite_has_wal_fix
from bowershelf.migrate import MIGRATIONS, MigrationError, migrate
from tests.conftest import PASSPHRASE, cheap_hasher, make_client
from tests.records import EAN13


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
        kept_history = [(*row, None) for row in history]
        assert [tuple(row) for row in connection.execute("SELECT * FROM history")] == kept_history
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
    before["history"] = [(*row, None) for row in before["history"]]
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
    *records, history = before
    with Database(path).read() as connection:
        assert contents(connection) == [*records, [(*row, None) for row in history]]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_data_from_v1_0_0_is_unchanged(tmp_path: Path) -> None:
    sixth = tmp_path / "sixth"
    sixth.mkdir()
    for path in sorted(MIGRATIONS.glob("*.sql"))[:6]:
        shutil.copy(path, sixth)
    path = tmp_path / "bowershelf.db"
    assert migrate(path, sixth) == 6
    password_hash = cheap_hasher().hash(PASSPHRASE)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (password_hash, _AT, _AT),
        )
        for statement in (*_ONE_OF_EACH, *_SINCE_V041):
            connection.execute(statement, {"at": _AT, "code": EAN13})

    def contents(connection: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in sorted(row[0] for row in names.fetchall())
        }

    with Database(path).read() as connection:
        before = contents(connection)
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    with Database(path).read() as connection:
        after = contents(connection)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    kept = as_kept(before)
    assert {table: after[table] for table in kept} == kept
    assert after["title_keys"] == []
    assert after["import_jobs"] == []
    assert after["import_job_rows"] == []

    app = create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)
    with make_client(app) as client:
        signed_in = client.post("/api/v1/session", json={"username": "one", "password": PASSPHRASE})
        assert signed_in.status_code == 200, signed_in.text
        listed = client.get("/api/v1/titles").json()
    assert [item["name"] for item in listed["items"]] == ["Album One"]
    with Database(path).read() as connection:
        again = connection.execute("SELECT DISTINCT title_id FROM title_keys").fetchall()
    assert [row[0] for row in again] == ["t"]


def test_data_from_v1_1_0_is_unchanged(tmp_path: Path) -> None:
    seventh = tmp_path / "seventh"
    seventh.mkdir()
    for script in sorted(MIGRATIONS.glob("*.sql"))[:7]:
        shutil.copy(script, seventh)
    path = tmp_path / "bowershelf.db"
    assert migrate(path, seventh) == 7
    password_hash = cheap_hasher().hash(PASSPHRASE)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (password_hash, _AT, _AT),
        )
        for statement in (*_ONE_OF_EACH, *_SINCE_V041, *_IMPORT_JOB):
            connection.execute(statement, {"at": _AT, "code": EAN13})

    def contents(connection: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in sorted(row[0] for row in names.fetchall())
        }

    with Database(path).read() as connection:
        before = contents(connection)
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    with Database(path).read() as connection:
        after = contents(connection)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    kept = as_kept(before)
    assert {table: after[table] for table in kept} == kept
    assert after["title_keys"] == []
    assert after["cover_refusals"] == []
    assert after["cover_backlog"] == []

    app = create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)
    with make_client(app) as client:
        signed_in = client.post("/api/v1/session", json={"username": "one", "password": PASSPHRASE})
        assert signed_in.status_code == 200, signed_in.text
        listed = client.get("/api/v1/titles").json()
    assert [item["name"] for item in listed["items"]] == ["Album One"]
    with Database(path).read() as connection:
        again = connection.execute("SELECT DISTINCT title_id FROM title_keys").fetchall()
    assert [row[0] for row in again] == ["t"]


def test_data_from_v0_4_1_is_unchanged(tmp_path: Path) -> None:
    fourth = tmp_path / "fourth"
    fourth.mkdir()
    for name in _V041:
        shutil.copy(MIGRATIONS / name, fourth)
    path = tmp_path / "bowershelf.db"
    assert migrate(path, fourth) == 4
    password_hash = cheap_hasher().hash(PASSPHRASE)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (password_hash, _AT, _AT),
        )
        for statement in _ONE_OF_EACH:
            connection.execute(statement, {"at": _AT, "code": EAN13})

    def contents(connection: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in sorted(row[0] for row in names.fetchall())
        }

    with Database(path).read() as connection:
        before = contents(connection)
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    with Database(path).read() as connection:
        after = contents(connection)
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    before["history"] = [(*row, None) for row in before["history"]]
    assert {table: after[table] for table in before} == before
    assert after["barcode_memory"] == []
    assert after["title_keys"] == []

    app = create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)
    with make_client(app) as client:
        signed_in = client.post("/api/v1/session", json={"username": "one", "password": PASSPHRASE})
        assert signed_in.status_code == 200, signed_in.text
        listed = client.get("/api/v1/titles").json()
    assert [item["name"] for item in listed["items"]] == ["Album One"]
    with Database(path).read() as connection:
        remembered = connection.execute("SELECT code, name FROM barcode_memory").fetchall()
    assert [tuple(row) for row in remembered] == [(EAN13, "Album One")]
    with Database(path).read() as connection:
        indexed = connection.execute("SELECT DISTINCT title_id FROM title_keys").fetchall()
    assert [row[0] for row in indexed] == ["t"]


_V041 = ("0001_initial.sql", "0002_web_app.sql", "0003_lookups.sql", "0004_offline.sql")
# A row in every table of v0.4.1, beside its user and the feed id the first migration makes.
_ONE_OF_EACH = (
    "INSERT INTO sessions VALUES ('s', 'u', 1, 1)",
    "INSERT INTO locations (id, name, created_at, updated_at) VALUES ('l', 'Shelf', :at, :at)",
    "INSERT INTO titles (id, category, name, details, details_version, created_at, updated_at)"
    " VALUES ('t', 'vinyl', 'Album One', '{}', 1, :at, :at)",
    "INSERT INTO title_barcodes VALUES ('t', :code)",
    "INSERT INTO copies (id, title_id, location_id, details, details_version, created_at,"
    " updated_at) VALUES ('c', 't', 'l', '{\"media_condition\": \"NM\"}', 1, :at, :at)",
    "INSERT INTO changes (entity_type, entity_id, op, version, data)"
    " VALUES ('title', 't', 'upsert', 1, '{}')",
    "INSERT INTO history (at, user_id, entity_type, entity_id, version, action, fields)"
    " VALUES (:at, 'u', 'title', 't', 1, 'create', '{}')",
    "INSERT INTO photos (id, copy_id, width, height, created_at, updated_at)"
    " VALUES ('p', 'c', 2, 3, :at, :at)",
    "INSERT INTO wishlist_entries (id, title_id, user_id, created_at, updated_at)"
    " VALUES ('w', 't', 'u', :at, :at)",
    "INSERT INTO wishlist_marks VALUES ('w', 'u', :at)",
    "INSERT INTO title_search VALUES ('t', 'album one')",
    "INSERT INTO lookup_cache VALUES ('discogs', '0.4.1:release:1', '{}', 1)",
    "INSERT INTO covers (id, title_id, source, ref, width, height, created_at, updated_at)"
    " VALUES ('v', 't', 'coverart', '1', 2, 3, :at, :at)",
    "INSERT INTO cover_jobs VALUES ('t', 'u', 'none', 1, 1, 1)",
    "INSERT INTO import_batches VALUES ('b', :at, 'u', 'magic', 'moxfield', 'shared', 'd',"
    " 1, 1, 0, 0)",
    "INSERT INTO import_rows VALUES (1, 'b', 'magic', 'moxfield', 'shared', 'k', 'k', 'n', 'd',"
    " 1, 'c')",
    "INSERT INTO scans (id, user_id, code, created_at, updated_at)"
    " VALUES ('n', 'u', :code, :at, :at)",
    "INSERT INTO duplicates (id, kind, first_id, second_id, created_at, updated_at)"
    " VALUES ('d', 'title', 't', 't2', :at, :at)",
)
# The tables of the import that runs on the server, new in v1.1.0.
_IMPORT_JOB = (
    "INSERT INTO import_jobs (id, user_id, category, importer, owner, state, changed_at)"
    " VALUES ('j', 'u', 'board_game', 'bgg', 'shared', 'done', 1)",
    "INSERT INTO import_job_rows VALUES ('j', 1, '13', '{}', NULL, 'none')",
)
# The two tables that came after v0.4.1.
_SINCE_V041 = (
    "INSERT INTO barcode_memory VALUES (:code, 't', 'vinyl', 'Album One', NULL, NULL, :at)",
    "INSERT INTO title_keys VALUES ('t', 'discogs:1')",
)


def built(tmp_path: Path, count: int) -> Path:
    """A database as the version with the first ``count`` migrations made it."""
    directory = tmp_path / f"first-{count}"
    directory.mkdir()
    for script in sorted(MIGRATIONS.glob("*.sql"))[:count]:
        shutil.copy(script, directory)
    path = tmp_path / "bowershelf.db"
    assert migrate(path, directory) == count
    return path


def everything(path: Path) -> dict[str, list[tuple[object, ...]]]:
    with Database(path).read() as connection:
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            table: [tuple(row) for row in connection.execute(f"SELECT * FROM {table}")]  # noqa: S608
            for table in sorted(row[0] for row in names.fetchall())
        }


Contents = dict[str, list[tuple[object, ...]]]


def as_kept(before: Contents) -> Contents:
    """What the update may change: the index of titles is emptied, to be filled again, and the
    rows of a waiting import and of the history gain an empty column.
    """
    kept = {table: rows for table, rows in before.items() if table != "title_keys"}
    for table in ("import_job_rows", "history"):
        if table in kept:
            kept[table] = [(*row, None) for row in kept[table]]
    return kept


def indexed(contents: Contents) -> set[object]:
    return {row[0] for row in contents["title_keys"]}


def test_v1_2_0_data_is_untouched(tmp_path: Path) -> None:
    path = built(tmp_path, 8)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (cheap_hasher().hash(PASSPHRASE), _AT, _AT),
        )
        for statement in (*_ONE_OF_EACH, *_SINCE_V041, *_IMPORT_JOB):
            connection.execute(statement, {"at": _AT, "code": EAN13})
        connection.execute("INSERT INTO cover_refusals VALUES ('t', 'coverart', 'u', ?)", (_AT,))
        # As v1.2.0 leaves them once it has looked through both.
        connection.execute("INSERT INTO cover_backlog VALUES ('vinyl', 2), ('cd', 2)")

    before = everything(path)
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)
    after = everything(path)
    kept = as_kept(before)
    assert {table: after[table] for table in kept} == kept
    assert indexed(after) == indexed(before)


def test_v1_3_0_data_is_untouched(tmp_path: Path) -> None:
    """A row in every table stays as it is, but for the job that was given up on."""
    path = built(tmp_path, 8)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (cheap_hasher().hash(PASSPHRASE), _AT, _AT),
        )
        for statement in (*_ONE_OF_EACH, *_SINCE_V041, *_IMPORT_JOB):
            connection.execute(statement, {"at": _AT, "code": EAN13})
        connection.execute("INSERT INTO cover_refusals VALUES ('t', 'coverart', 'u', ?)", (_AT,))
        connection.execute("INSERT INTO cover_backlog VALUES ('vinyl', 2), ('cd', 2)")
        connection.execute(
            "INSERT INTO titles (id, category, name, details, details_version, created_at,"
            " updated_at) VALUES ('f', 'vinyl', 'Failed Album', '{\"discogs_id\": 2}', 1, ?, ?)",
            (_AT, _AT),
        )

    def start() -> None:
        create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)

    # What any start makes of rows written by hand: the search index. A start would also
    # migrate, which is for later.
    registry = load_registry(MODULES)
    for fill_missing in (search.fill_missing, memory.fill_missing, duplicates.fill_missing):
        fill_missing(Database(path), registry)
    with Database(path).write() as connection:
        connection.execute("INSERT OR REPLACE INTO cover_jobs VALUES ('f', 'u', 'failed', 6, 1, 1)")

    before = everything(path)
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    start()
    after = everything(path)
    assert indexed(after) == indexed(before)
    before = as_kept(before)
    after = {table: after[table] for table in before}
    jobs_before, jobs_after = before.pop("cover_jobs"), after.pop("cover_jobs")
    assert after == before
    [(title, user, state, attempts, queued, _)] = [row for row in jobs_after if row[0] == "f"]
    assert (title, user, state, attempts, queued) == ("f", "u", "waiting", 0, 0)
    assert [row for row in jobs_after if row[0] != "f"] == [r for r in jobs_before if r[0] != "f"]


def test_v1_4_0_data_is_untouched(tmp_path: Path) -> None:
    """The update writes no row: nobody has a play, a rating or a status because of it."""
    path = built(tmp_path, 8)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (cheap_hasher().hash(PASSPHRASE), _AT, _AT),
        )
        for statement in (*_ONE_OF_EACH, *_SINCE_V041, *_IMPORT_JOB):
            connection.execute(statement, {"at": _AT, "code": EAN13})
        connection.execute("INSERT INTO cover_refusals VALUES ('t', 'coverart', 'u', ?)", (_AT,))
        connection.execute("INSERT INTO cover_backlog VALUES ('vinyl', 2), ('cd', 2)")
    before = everything(path)
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)
    after = everything(path)
    kept = as_kept(before)
    assert {table: after[table] for table in kept} == kept
    assert indexed(after) == indexed(before)
    assert after["plays"] == after["ratings"] == after["statuses"] == []
    assert after["playtimes"] == after["import_skips"] == after["match_jobs"] == []


def test_v1_5_0_data_is_untouched(tmp_path: Path) -> None:
    """Every record stays. The new columns are empty, and which titles were ever owned is read
    from the copies there are and from the history of those that were purged.
    """
    path = built(tmp_path, 10)
    with Database(path).write() as connection:
        connection.execute(
            "INSERT INTO users (id, username, display_name, password_hash, created_at, updated_at)"
            " VALUES ('u', 'one', 'One', ?, ?, ?)",
            (cheap_hasher().hash(PASSPHRASE), _AT, _AT),
        )
        for statement in (*_ONE_OF_EACH, *_SINCE_V041, _IMPORT_JOB[0], *_SINCE_V120):
            connection.execute(statement, {"at": _AT, "code": EAN13})
        for title_id in ("owned", "binned", "purged", "wanted"):
            connection.execute(
                "INSERT INTO titles (id, category, name, details, details_version, created_at,"
                " updated_at) VALUES (?, 'board_game', ?, '{}', 1, ?, ?)",
                (title_id, title_id, _AT, _AT),
            )
            connection.execute(
                "INSERT INTO changes (entity_type, entity_id, op, version, data)"
                " VALUES ('title', ?, 'upsert', 1, '{}')",
                (title_id,),
            )
        for copy_id, title_id, deleted in (("c1", "owned", None), ("c2", "binned", _LATER)):
            connection.execute(
                "INSERT INTO copies (id, title_id, quantity, details, details_version,"
                " created_at, updated_at, deleted_at) VALUES (?, ?, 1, '{}', 1, ?, ?, ?)",
                (copy_id, title_id, _AT, _AT, deleted),
            )
        connection.execute(
            "INSERT INTO history (at, user_id, entity_type, entity_id, version, action, fields)"
            " VALUES (?, 'u', 'copy', 'c3', 1, 'create', ?)",
            (_AT, '{"title_id": {"old": null, "new": "purged"}}'),
        )
        connection.execute(
            "INSERT INTO wishlist_entries (id, title_id, user_id, created_at, updated_at)"
            " VALUES ('w2', 'wanted', 'u', ?, ?)",
            (_AT, _AT),
        )
    # What any start makes of rows written by hand: the search index.
    registry = load_registry(MODULES)
    older = built_columns(path)
    for fill_missing in (search.fill_missing, memory.fill_missing, duplicates.fill_missing):
        fill_missing(Database(path), registry)

    def by_old_columns() -> Contents:
        with Database(path).read() as connection:
            return {
                table: [
                    tuple(row)
                    for row in connection.execute(f"SELECT {columns} FROM {table}")  # noqa: S608
                ]
                for table, columns in older.items()
                if table != "title_keys"
            }

    before = by_old_columns()
    assert [table for table, rows in before.items() if not rows] == []
    assert migrate(path) == 11
    create_app(Settings(config_dir=tmp_path), hasher=cheap_hasher(), background=False)
    assert by_old_columns() == before
    with Database(path).read() as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        plays = connection.execute("SELECT app, app_key_id FROM plays").fetchall()
        assert [tuple(row) for row in plays] == [(None, None), (None, None)]
        assert connection.execute("SELECT COUNT(app) FROM history").fetchone()[0] == 0
        assert connection.execute("SELECT * FROM app_keys").fetchall() == []
        ever = dict(connection.execute("SELECT title_id, ever_owned FROM title_feed").fetchall())
    assert [ever[key] for key in ("owned", "binned", "purged", "wanted")] == [1, 1, 1, 0]


def built_columns(path: Path) -> dict[str, str]:
    """The columns of every table, as they are now."""
    with Database(path).read() as connection:
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        return {
            table: ", ".join(
                row["name"] for row in connection.execute(f"PRAGMA table_info({table})")
            )
            for table in sorted(row[0] for row in names.fetchall())
        }


# A row in every table that came after v1.2.0, and in the one that gained a column.
_SINCE_V120 = (
    "INSERT INTO import_job_rows (job_id, line, ref, row, found, reason, options)"
    " VALUES ('j', 1, '13', '{}', NULL, 'none', NULL)",
    "INSERT INTO cover_refusals VALUES ('t', 'coverart', 'u', :at)",
    "INSERT INTO cover_backlog VALUES ('vinyl', 2), ('cd', 2)",
    "INSERT INTO plays (id, title_id, played_on, user_ids, created_at, updated_at)"
    " VALUES ('p1', 't', '2026-01-01', '[\"u\"]', :at, :at),"
    " ('p2', 't', '2026-01-02', '[\"u\"]', :at, :at)",
    "INSERT INTO ratings (id, title_id, user_id, half_stars, created_at, updated_at)"
    " VALUES ('r', 't', 'u', 7, :at, :at)",
    "INSERT INTO statuses (id, title_id, user_id, status, set_at, created_at, updated_at)"
    " VALUES ('s', 't', 'u', 'finished', :at, :at, :at)",
    "INSERT INTO playtimes (id, title_id, user_id, source, ref, minutes, created_at, updated_at)"
    " VALUES ('h', 't', 'u', 'steam', '10', 90, :at, :at)",
    "INSERT INTO import_skips VALUES ('video_game', 'steam', 'shared', '10')",
    "INSERT INTO match_jobs VALUES ('t', 'steam', '10', 'u', 'waiting', 1)",
)
