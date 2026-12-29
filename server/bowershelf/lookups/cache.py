"""What the vendors have said, kept no longer than each allows.

Keys start with the app's version, so an upgrade never reads an old shape. Both calls
that write take the database's write lock, so never call them inside a transaction.
"""

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

from bowershelf import __version__
from bowershelf.clock import Clock
from bowershelf.db import Database
from bowershelf.lookups.contract import Vendor

_CHUNK = 500


def search_key(text: str) -> str:
    """The key for a search whose words must not be stored: a digest of them."""
    words = " ".join(text.split())
    return "search:" + hashlib.sha256(words.encode()).hexdigest()


class Cache:
    def __init__(self, database: Database, clock: Clock) -> None:
        self._database = database
        self._clock = clock

    def _now(self) -> int:
        return int(self._clock.now().timestamp())

    def get(self, vendor: Vendor, key: str) -> Any:
        """The stored value, or ``None``."""
        return self.get_many(vendor, [key]).get(key)

    def get_many(self, vendor: Vendor, keys: Sequence[str]) -> dict[str, Any]:
        """Those of the keys that are stored and have not expired."""
        stored = {f"{__version__}:{key}": key for key in keys}
        wanted = list(stored)
        found: dict[str, Any] = {}
        now = self._now()
        with self._database.read() as connection:
            for start in range(0, len(wanted), _CHUNK):
                part = wanted[start : start + _CHUNK]
                rows = connection.execute(
                    "SELECT key, body FROM lookup_cache WHERE vendor = ? AND expires_at > ?"  # noqa: S608
                    f" AND key IN ({', '.join('?' * len(part))})",
                    (vendor.key, now, *part),
                )
                found.update({stored[row["key"]]: json.loads(row["body"]) for row in rows})
        return found

    def put_many(self, vendor: Vendor, items: Mapping[str, object]) -> None:
        if not items:
            return
        expires = self._now() + vendor.cache_seconds
        rows = [
            (vendor.key, f"{__version__}:{key}", json.dumps(value, ensure_ascii=False), expires)
            for key, value in items.items()
        ]
        with self._database.write() as connection:
            connection.executemany(
                "INSERT OR REPLACE INTO lookup_cache (vendor, key, body, expires_at)"
                " VALUES (?, ?, ?, ?)",
                rows,
            )

    def remove(self, vendor: Vendor, keys: Sequence[str]) -> None:
        with self._database.write() as connection:
            connection.executemany(
                "DELETE FROM lookup_cache WHERE vendor = ? AND key = ?",
                [(vendor.key, f"{__version__}:{key}") for key in keys],
            )

    def expire(self) -> int:
        """Remove what may no longer be shown."""
        with self._database.write() as connection:
            removed = connection.execute(
                "DELETE FROM lookup_cache WHERE expires_at <= ?", (self._now(),)
            )
            return removed.rowcount
