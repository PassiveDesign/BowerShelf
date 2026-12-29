"""What the services said about a scanned code, kept for a short while."""

import threading
from datetime import datetime, timedelta

from bowershelf.clock import Clock


class ScanAnswers:
    """What each service said about a code, for an hour, in memory only.

    So a code scanned from Home and then from a type asks each service once. Trouble is not
    kept. Nothing is written to disk: the shop's terms do not address storing.
    """

    MOST = 200
    KEPT = timedelta(hours=1)

    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._held: dict[tuple[str, str], tuple[datetime, object]] = {}
        self._lock = threading.Lock()

    def get(self, vendor: str, code: str) -> object | None:
        with self._lock:
            held = self._held.get((vendor, code))
            if held is None:
                return None
            at, said = held
            if self._clock.now() - at >= self.KEPT:
                del self._held[(vendor, code)]
                return None
            return said

    def put(self, vendor: str, code: str, said: object) -> None:
        with self._lock:
            self._held.pop((vendor, code), None)
            self._held[(vendor, code)] = (self._clock.now(), said)
            while len(self._held) > self.MOST:
                del self._held[next(iter(self._held))]
