"""The one way out to the vendors: paced, backing off, fixed hosts, bounded, silent."""

import logging
from collections.abc import Iterator
from dataclasses import replace

import httpx2
import pytest

from bowershelf.lookups.contract import (
    Busy,
    Failed,
    NotConfigured,
    NotFound,
    Queued,
    Refused,
    Unreachable,
    Unreadable,
    Vendor,
)
from bowershelf.lookups.http import MAX_IMAGE, MAX_JSON, Web
from tests.conftest import FakeClock, FakeVendors

HOST = "api.example.test"
URL = f"https://{HOST}/thing"
ARCHIVE = "archive.example.test"

VENDOR = Vendor(
    key="one",
    label="Vendor One",
    hosts={HOST: 2.0, "other.example.test": 2.0, ARCHIVE: 0.0, ".archive.example.test": 0.0},
    probe=lambda web: None,
    needs=("BOWERSHELF_DISCOGS_TOKEN",),
)


class Net:
    def __init__(self) -> None:
        self.clock = FakeClock()
        self.vendors = FakeVendors()
        self.slept: list[float] = []
        self.web = Web(
            {"BOWERSHELF_DISCOGS_TOKEN": "invented-key"},
            "",
            self.clock,
            sleep=self.sleep,
            transport=self.vendors,
        )

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.clock.advance(seconds=seconds)

    def answer(self, *answers: httpx2.Response, path: str = "/thing", host: str = HOST) -> None:
        self.vendors.register("GET", host, path, *answers)

    def get(self, url: str = URL) -> object:
        return self.web.get_json(VENDOR, url)


@pytest.fixture
def net() -> Net:
    return Net()


def ok() -> httpx2.Response:
    return httpx2.Response(200, json={"fine": True})


@pytest.mark.parametrize("status", [429, 503])
def test_429_and_503_back_off(net: Net, status: int) -> None:
    refusal = httpx2.Response(status)
    net.answer(refusal, refusal, ok(), refusal)
    with pytest.raises(Busy) as caught:
        net.get()
    assert caught.value.seconds == 30
    assert net.web.state(VENDOR) == "busy"
    with pytest.raises(Busy) as caught:
        net.get()
    assert (caught.value.seconds, len(net.vendors.calls)) == (30, 1)

    net.clock.advance(seconds=29)
    with pytest.raises(Busy):
        net.get()
    assert len(net.vendors.calls) == 1
    net.clock.advance(seconds=1)
    with pytest.raises(Busy) as caught:
        net.get()
    assert (caught.value.seconds, len(net.vendors.calls)) == (60, 2)

    net.clock.advance(seconds=60)
    assert net.get() == {"fine": True}
    assert net.web.state(VENDOR) == "ok"
    net.clock.advance(seconds=5)
    with pytest.raises(Busy) as caught:
        net.get()
    assert caught.value.seconds == 30  # the success reset the count


@pytest.mark.parametrize(
    ("header", "seconds"),
    [("120", 120), ("7", 30), ("999999", 3600), ("soon", 30), ("-5", 30), ("9" * 5000, 30)],
)
def test_retry_after_is_honoured_when_longer(net: Net, header: str, seconds: int) -> None:
    net.answer(httpx2.Response(429, headers={"Retry-After": header}))
    with pytest.raises(Busy) as caught:
        net.get()
    assert caught.value.seconds == seconds


def test_the_wait_never_passes_fifteen_minutes(net: Net) -> None:
    net.answer(httpx2.Response(503))
    waits = []
    for _ in range(12):
        with pytest.raises(Busy) as caught:
            net.get()
        waits.append(caught.value.seconds)
        net.clock.advance(seconds=caught.value.seconds)
    assert waits[:6] == [30, 60, 120, 240, 480, 900]
    assert set(waits[5:]) == {900}


def test_calls_to_one_host_keep_their_distance(net: Net) -> None:
    net.answer(ok())
    net.answer(ok(), host="other.example.test")
    net.get()
    assert net.slept == []
    net.get("https://other.example.test/thing")
    assert net.slept == []
    net.get()
    assert net.slept == [2.0]


@pytest.mark.parametrize(
    "url",
    [
        f"http://{HOST}/thing",
        "https://example.test/thing",
        f"https://{HOST}.example.test/thing",
        "https://notarchive.example.test/thing",
        f"https://someone@{HOST}/thing",
        f"https://{HOST}@example.test/thing",
        f"https://{HOST}:8443/thing",
    ],
)
def test_only_the_vendors_hosts_are_called(net: Net, url: str) -> None:
    with pytest.raises(Failed):
        net.get(url)
    with pytest.raises(Failed):
        net.web.get_image(VENDOR, url)
    assert net.vendors.calls == []


def to(location: str) -> httpx2.Response:
    return httpx2.Response(307, headers={"Location": location})


def test_redirects_stay_with_the_vendor(net: Net) -> None:
    net.answer(to(f"http://a1.{ARCHIVE}/picture"))
    net.answer(httpx2.Response(200, content=b"picture"), path="/picture", host=f"a1.{ARCHIVE}")
    assert net.web.get_image(VENDOR, URL) == b"picture"
    assert net.vendors.urls() == [URL, f"https://a1.{ARCHIVE}/picture"]
    assert all("authorization" not in call.headers for call in net.vendors.calls)

    net.vendors.calls.clear()
    net.answer(to("https://example.test/picture"))
    with pytest.raises(Failed):
        net.web.get_image(VENDOR, URL)
    assert len(net.vendors.calls) == 1

    net.vendors.calls.clear()
    net.answer(to("/thing"))
    with pytest.raises(Failed):
        net.web.get_image(VENDOR, URL)
    assert len(net.vendors.calls) == 5  # four redirects followed, a fifth refused

    net.vendors.calls.clear()
    with pytest.raises(Failed):
        net.get()  # nothing but a picture follows redirects
    assert len(net.vendors.calls) == 1


@pytest.mark.parametrize(
    ("status", "problem", "state"),
    [
        (404, NotFound, "ok"),
        (401, Refused, "refused"),
        (403, Refused, "refused"),
        (500, Unreachable, "failed"),
        (502, Unreachable, "failed"),
        (504, Unreachable, "failed"),
    ],
)
def test_each_answer_has_its_problem(
    net: Net, status: int, problem: type[Exception], state: str
) -> None:
    net.answer(httpx2.Response(status))
    with pytest.raises(problem):
        net.get()
    assert net.web.state(VENDOR) == state


def test_oversized_bodies_are_cut_off(net: Net) -> None:
    net.answer(httpx2.Response(200, content=b" " * (MAX_JSON + 1)))
    with pytest.raises(Failed):
        net.get()
    net.answer(httpx2.Response(200, content=b"x" * (MAX_IMAGE + 1)))
    with pytest.raises(Failed):
        net.web.get_image(VENDOR, URL)
    net.answer(httpx2.Response(200, content=b"x" * (MAX_JSON + 1)))
    assert len(net.web.get_image(VENDOR, URL)) == MAX_JSON + 1


def test_a_slow_reply_is_given_up(net: Net) -> None:
    def slowly() -> Iterator[bytes]:
        for _ in range(5):
            net.clock.advance(seconds=8)
            yield b"x" * 70_000

    net.vendors.register("GET", HOST, "/thing", lambda r: httpx2.Response(200, content=slowly()))
    with pytest.raises(Unreachable):
        net.web.get_image(VENDOR, URL)


def test_a_request_they_refuse_to_understand_is_not_an_outage(net: Net) -> None:
    net.answer(httpx2.Response(400))
    with pytest.raises(Failed) as raised:
        net.get()
    assert not isinstance(raised.value, Unreachable)


def trickle(net: Net, sent: list[int], piece: bytes, **headers: str) -> None:
    """A reply that arrives a few bytes at a time, five seconds apart, as a slow host sends it."""

    def slowly() -> Iterator[bytes]:
        for number in range(200):
            net.clock.advance(seconds=5)
            sent.append(number)
            yield piece if number else piece + b"x"

    net.vendors.register(
        "GET", HOST, "/thing", lambda r: httpx2.Response(200, headers=headers, content=slowly())
    )


def test_a_trickled_reply_is_given_up_in_time(net: Net) -> None:
    sent: list[int] = []
    trickle(net, sent, b"x")
    with pytest.raises(Failed):
        net.web.get_image(VENDOR, URL)
    assert len(sent) == 5  # 25 s: the first piece past the limit


def test_a_compressed_trickle_that_decodes_to_nothing_is_given_up(net: Net) -> None:
    sent: list[int] = []

    def slowly() -> Iterator[bytes]:
        # The start of a gzip stream with a file name that never ends: no output at all.
        yield b"\x1f\x8b\x08\x08\x00\x00\x00\x00\x00\x03"
        for number in range(200):
            net.clock.advance(seconds=5)
            sent.append(number)
            yield b"a"

    net.vendors.register(
        "GET",
        HOST,
        "/thing",
        lambda r: httpx2.Response(200, headers={"Content-Encoding": "gzip"}, content=slowly()),
    )
    with pytest.raises(Failed):
        net.web.get_image(VENDOR, URL)
    assert len(sent) == 5


def test_closing_stops_a_reply_being_read(net: Net) -> None:
    sent: list[int] = []

    def slowly() -> Iterator[bytes]:
        for number in range(200):
            if number == 2:
                net.web.close()
            sent.append(number)
            yield b"x"

    net.vendors.register("GET", HOST, "/thing", lambda r: httpx2.Response(200, content=slowly()))
    with pytest.raises(Failed, match="stopping"):
        net.web.get_image(VENDOR, URL)
    assert len(sent) == 3


@pytest.mark.parametrize(
    "content", [b"{", b"[" * 100_000, b'{"name": "\\ud800"}', b'{"n": NaN}', b""]
)
def test_broken_json_is_a_failure(net: Net, content: bytes) -> None:
    net.answer(httpx2.Response(200, content=content))
    with pytest.raises(Failed):
        net.get()


def test_a_closed_client_calls_nothing(net: Net) -> None:
    net.answer(ok())
    net.get()
    net.web.close()
    with pytest.raises(Failed):
        net.get()
    assert len(net.vendors.calls) == 1


def test_the_state_and_the_agent(net: Net) -> None:
    bare = Web({}, "owner@example.test", net.clock, transport=net.vendors)
    assert bare.state(VENDOR) == "no_key"
    assert net.web.state(VENDOR) == "unused"
    with pytest.raises(NotConfigured, match="BOWERSHELF_DISCOGS_TOKEN"):
        bare.key("BOWERSHELF_DISCOGS_TOKEN")
    net.answer(ok())
    net.get()
    named = Vendor("two", "Two", {HOST: 0}, lambda web: None, contact_in_agent=True)
    bare.get_json(named, URL)
    first, second = (call.headers["user-agent"] for call in net.vendors.calls)
    assert first.startswith("BowerShelf/") and first.endswith(
        " +https://github.com/PassiveDesign/BowerShelf"
    )
    assert second.endswith(" ( owner@example.test )")


def test_the_key_is_in_no_log_line_or_message(net: Net, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger="bowershelf")
    headers = {"Authorization": f"Discogs token={net.web.key('BOWERSHELF_DISCOGS_TOKEN')}"}

    def times_out(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout(f"timed out with {request.headers['authorization']}")

    texts = []
    for answer in (times_out, httpx2.Response(401), httpx2.Response(500), httpx2.Response(429)):
        net.vendors.register("GET", HOST, "/thing", answer)
        with pytest.raises(Exception) as caught:
            net.web.get_json(VENDOR, URL, headers=headers)
        texts.append(f"{caught.value!r} {caught.value.__cause__!r}")
        assert caught.value.__suppress_context__ or caught.value.__context__ is None
    assert "Vendor One" in caplog.text
    assert "invented-key" not in caplog.text + " ".join(texts)


def test_form_and_text_bodies(net: Net) -> None:
    net.vendors.json(HOST, "/thing", {"fine": True}, method="POST")
    assert net.web.post_form(VENDOR, URL, {"client_secret": "invented"}) == {"fine": True}
    net.web.post_text(VENDOR, URL, "fields name;", {"Client-ID": "one"})
    form, text = net.vendors.calls
    assert form.headers["content-type"] == "application/x-www-form-urlencoded"
    assert form.content == b"client_secret=invented" and "invented" not in str(form.url)
    assert (text.content, text.headers["client-id"]) == (b"fields name;", "one")
    assert text.headers["content-type"] == "text/plain; charset=utf-8"


def test_a_token_is_held_renewed_and_in_no_log(net: Net, caplog: pytest.LogCaptureFixture) -> None:
    made: list[str] = []

    def make() -> tuple[str, float]:
        made.append(f"invented-{len(made)}")
        return made[-1], 3600.0

    with caplog.at_level(logging.DEBUG):
        assert net.web.token(VENDOR, make) == "invented-0"
        net.clock.advance(seconds=3600 - 61)
        assert net.web.token(VENDOR, make) == "invented-0"
        net.clock.advance(seconds=1)
        assert net.web.token(VENDOR, make) == "invented-1"
        net.web.forget_token(VENDOR)
        assert net.web.token(VENDOR, make) == "invented-2"
    assert "invented" not in caplog.text


def test_xml_is_read(net: Net) -> None:
    net.answer(httpx2.Response(200, content=b'<?xml version="1.0" encoding="utf-8"?><a><b/></a>'))
    root = net.web.get_xml(VENDOR, URL)
    assert [child.tag for child in root] == ["b"]


@pytest.mark.parametrize(
    "content",
    [
        b'<!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>',
        b"<!doctype a><a/>",
        b"<a>",
        b"\xff\xfe<a/>",
    ],
)
def test_xml_that_cannot_be_trusted_is_refused(net: Net, content: bytes) -> None:
    net.answer(httpx2.Response(200, content=content))
    with pytest.raises(Failed):
        net.web.get_xml(VENDOR, URL)


@pytest.mark.parametrize(("meaning", "expected"), [("busy", Busy), ("refused", Refused)])
def test_a_vendor_can_mean_something_else_by_a_status(
    net: Net, meaning: str, expected: type[Exception]
) -> None:
    vendor = replace(VENDOR, statuses={500: meaning}, first_wait=45)
    net.answer(httpx2.Response(500))
    with pytest.raises(expected) as caught:
        net.web.get_json(vendor, URL)
    if isinstance(caught.value, Busy):
        assert caught.value.seconds == 45


def queued() -> httpx2.Response:
    return httpx2.Response(202, content=b"<message>not read</message>")


def test_a_queued_reply_is_told_apart_only_where_it_is_expected(net: Net) -> None:
    net.answer(queued())
    with pytest.raises(Queued):
        net.web.get_xml(VENDOR, URL, queues=True)
    assert net.web.state(VENDOR) == "ok"
    net.clock.advance(seconds=5)
    with pytest.raises(Queued):  # no strike and no block: the next call goes out
        net.web.get_xml(VENDOR, URL, queues=True)
    assert len(net.vendors.calls) == 2
    net.clock.advance(seconds=5)
    with pytest.raises(Failed, match="could not be reached"):
        net.web.get_xml(VENDOR, URL)


@pytest.mark.parametrize(
    "content",
    [
        b'<items totalitems="2"><item objectid="1">',
        b'<!DOCTYPE items [<!ENTITY a "b">]><items/>',
        b"\xff\xfe<items/>",
        b"<items>" + b" " * MAX_JSON + b"</items>",
    ],
    ids=["cut off", "doctype", "not utf-8", "too large"],
)
def test_a_reply_that_cannot_be_used_is_unreadable(net: Net, content: bytes) -> None:
    net.answer(httpx2.Response(200, content=content))
    with pytest.raises(Unreadable, match="Vendor One could not be reached"):
        net.web.get_xml(VENDOR, URL)


def test_other_statuses_are_read_only_when_named(net: Net) -> None:
    net.answer(httpx2.Response(400, content=b"<errors/>"))
    with pytest.raises(Failed):
        net.web.get_xml(VENDOR, URL)
    net.clock.advance(seconds=5)
    assert net.web.get_xml(VENDOR, URL, reads=frozenset({200, 400})).tag == "errors"
