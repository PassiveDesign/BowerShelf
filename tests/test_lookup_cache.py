"""The lookup cache keeps nothing longer than the vendor allows."""

from pathlib import Path

import pytest

from bowershelf.db import Database
from bowershelf.lookups import cache as cache_module
from bowershelf.lookups.cache import Cache, search_key
from bowershelf.lookups.contract import Vendor
from bowershelf.migrate import migrate
from tests.conftest import FakeClock

SHORT = Vendor("short", "Short", {}, lambda web: None, cache_seconds=5 * 60 * 60)
USUAL = Vendor("usual", "Usual", {}, lambda web: None)


@pytest.fixture
def database(tmp_path: Path) -> Database:
    migrate(tmp_path / "a.db")
    return Database(tmp_path / "a.db")


def rows(database: Database) -> int:
    with database.read() as connection:
        return int(connection.execute("SELECT COUNT(*) FROM lookup_cache").fetchone()[0])


@pytest.mark.parametrize(("vendor", "hours"), [(SHORT, 5), (USUAL, 24)])
def test_a_value_expires_to_the_second(database: Database, vendor: Vendor, hours: int) -> None:
    clock = FakeClock()
    cache = Cache(database, clock)
    cache.put_many(vendor, {"a": {"name": "Album One"}, "b": [1, 2]})
    clock.advance(hours=hours, seconds=-1)
    assert cache.get(vendor, "a") == {"name": "Album One"}
    assert cache.get_many(vendor, ["a", "b", "c"]) == {"a": {"name": "Album One"}, "b": [1, 2]}
    assert cache.expire() == 0
    clock.advance(seconds=1)
    assert cache.get(vendor, "a") is None
    assert rows(database) == 2
    assert cache.expire() == 2
    assert rows(database) == 0


def test_vendors_and_versions_do_not_share(
    database: Database, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = Cache(database, FakeClock())
    cache.put_many(USUAL, {"a": 1})
    assert cache.get(SHORT, "a") is None
    monkeypatch.setattr(cache_module, "__version__", "9.9.9")
    assert cache.get(USUAL, "a") is None


def test_many_keys_are_read_at_once(database: Database) -> None:
    cache = Cache(database, FakeClock())
    cache.put_many(USUAL, {str(number): number for number in range(1200)})
    assert len(cache.get_many(USUAL, [str(number) for number in range(1200)])) == 1200


def test_a_search_key_does_not_hold_the_words() -> None:
    key = search_key("Invented  Quest")
    assert "invented" not in key.lower() and "quest" not in key.lower()
    assert key == search_key(" Invented Quest ")
    assert key != search_key("Invented Quests")
