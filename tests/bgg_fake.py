"""A pretend BoardGameGeek for the import tests, and what drives a job. All invented."""

from typing import Any

import httpx2
from fastapi import FastAPI

from bowershelf.app import create_app
from bowershelf.categories.registry import Registry
from bowershelf.config import Settings
from tests.conftest import FakeClock, FakeVendors, cheap_hasher
from tests.vendor_replies import bgg_collection, bgg_entry, bgg_things

HOST = "boardgamegeek.com"
COLLECTION = "/xmlapi2/collection"
THING = "/xmlapi2/thing"


def text(content: str, status: int = 200) -> httpx2.Response:
    return httpx2.Response(status, text=content)


QUEUED = text("<message>accepted</message>", 202)


class Bgg:
    """A pretend BoardGameGeek: what it answers, and when it was called."""

    def __init__(self, vendors: FakeVendors, clock: FakeClock) -> None:
        self.vendors = vendors
        self.clock = clock
        self.times: list[float] = []
        self.batches: list[list[int]] = []
        self.parts: list[str] = []
        self.started = clock.now().timestamp()
        self.base: list[httpx2.Response] = []
        self.expansion: list[httpx2.Response] = [text(bgg_collection())]
        self.thing: list[httpx2.Response | None] = [None]  # None: what was asked for
        self.unknown: set[int] = set()
        self.owns(1, 2)
        vendors.register("GET", HOST, COLLECTION, self._collection)
        vendors.register("GET", HOST, THING, self._thing)

    def owns(self, *numbers: int) -> None:
        self.base = [text(bgg_collection(*(bgg_entry(n, collid=n) for n in numbers)))]

    def _next(self, answers: list[Any]) -> Any:
        self.times.append(self.clock.now().timestamp() - self.started)
        return answers.pop(0) if len(answers) > 1 else answers[0]

    def _collection(self, request: httpx2.Request) -> httpx2.Response:
        part = "expansion" if "subtype" in request.url.params else "base"
        self.parts.append(part)
        answer: httpx2.Response = self._next(getattr(self, part))
        return httpx2.Response(answer.status_code, content=answer.content)

    def _thing(self, request: httpx2.Request) -> httpx2.Response:
        numbers = [int(n) for n in request.url.params["id"].split(",")]
        self.batches.append(numbers)
        answer = self._next(self.thing)
        if answer is None:
            return text(bgg_things(*(n for n in numbers if n not in self.unknown)))
        return httpx2.Response(answer.status_code, content=answer.content)


def build(
    settings: Settings, clock: FakeClock, vendors: FakeVendors, registry: Registry | None = None
) -> FastAPI:
    return create_app(
        settings,
        registry=registry,
        clock=clock,
        hasher=cheap_hasher(),
        transport=vendors,
        sleep=lambda seconds: clock.advance(seconds=seconds),
        background=False,
    )


def drain(app: FastAPI, clock: FakeClock, steps: int = 500) -> None:
    for _ in range(steps):
        wait = app.state.import_jobs.step()
        if wait is None:
            return
        clock.advance(seconds=wait)
    raise AssertionError("The job never ended")
