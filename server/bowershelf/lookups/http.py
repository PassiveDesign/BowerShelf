"""The only way out to the vendors: fixed hosts, paced, backing off, and bounded.

Nothing here logs an address, a header or a reply, so a key cannot reach the log.
"""

import logging
import math
import threading
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, cast
from xml.etree import ElementTree

import httpx2

from bowershelf import __version__
from bowershelf.clock import Clock
from bowershelf.lookups.contract import (
    Busy,
    Failed,
    LookupProblem,
    NotConfigured,
    NotFound,
    Queued,
    Refused,
    Trouble,
    Unreachable,
    Unreadable,
    UsedUp,
    Vendor,
)
from bowershelf.security.body import parse_json, usable

logger = logging.getLogger("bowershelf")

# At INFO the client logs every address it calls, and at DEBUG every header: either can hold a
# key or an account. Held here, so that no way of starting the program lets them through.
for _client in ("httpx2", "httpcore2"):
    logging.getLogger(_client).setLevel(logging.WARNING)

HOMEPAGE = "https://github.com/PassiveDesign/BowerShelf"
MAX_JSON = 8 * 1024 * 1024
MAX_IMAGE = 10 * 1024 * 1024
TOTAL_SECONDS = 20
MAX_REDIRECTS = 4
LONGEST_WAIT = 900
LONGEST_ASKED_WAIT = 3600
TOKEN_MARGIN = 60  # a token is renewed this long before it ends
LONGEST_COUNT = 24 * 60 * 60  # the longest a used-up allowance is believed
UNREAD_RESET = 60 * 60
_REDIRECTS = frozenset({301, 302, 303, 307, 308})

State = Literal["no_key", "unused", "ok", "busy", "refused", "failed"]


class _Watched(httpx2.SyncByteStream):
    """The reply as it arrives, checked after every piece that comes off the wire.

    Checking the decoded content instead would miss a slow reply that fills no block, or that
    decompresses to nothing.
    """

    def __init__(self, stream: httpx2.SyncByteStream, check: Callable[[], None]) -> None:
        self._stream = stream
        self._check = check

    def __iter__(self) -> Iterator[bytes]:
        for piece in self._stream:
            self._check()
            yield piece

    def close(self) -> None:
        self._stream.close()


@dataclass
class _Host:
    lock: threading.Lock = field(default_factory=threading.Lock)
    next_at: float = 0.0
    blocked_until: float = 0.0
    strikes: int = 0
    used_up: bool = False  # blocked because no calls are left


def _gap(vendor: Vendor, host: str) -> float | None:
    """The pause this vendor wants for a host, or ``None`` when it is not theirs."""
    for pattern, seconds in vendor.hosts.items():
        if host == pattern or (pattern.startswith(".") and host.endswith(pattern)):
            return seconds
    return None


def image_address(vendor: Vendor, url: str | None) -> str | None:
    """The address, if a browser may load it: ``https`` and one of the vendor's image hosts."""
    if not url:
        return None
    try:
        address = httpx2.URL(url)
    except (httpx2.InvalidURL, ValueError):
        return None
    usable_address = (
        address.scheme == "https"
        and address.host in vendor.image_hosts
        and not address.userinfo
        and address.port is None
    )
    return url if usable_address else None


# A vendor's key and the first host a call asks. Redirects may lead on to hosts that differ
# from one picture to the next, so what becomes of the call is put down to where it began.
Address = tuple[str, str]


class Web:
    def __init__(
        self,
        keys: Mapping[str, str],
        contact: str,
        clock: Clock,
        sleep: Callable[[float], None] = time.sleep,
        transport: httpx2.BaseTransport | None = None,
    ) -> None:
        self._keys = keys
        self._contact = contact
        self._clock = clock
        self._sleep = sleep
        self._transport = transport
        self._client: httpx2.Client | None = None
        self._closed = False
        self._lock = threading.Lock()
        self._hosts: dict[str, _Host] = {}
        self._states: dict[str, State] = {}
        self._heard: dict[Address, int] = {}  # replies that were not trouble, counted
        self._local = threading.local()  # what this thread asks, and who watches it
        self._tokens: dict[str, tuple[str, float]] = {}  # in memory only
        self._token_lock = threading.Lock()
        # What a vendor's own code has found out and wants again, until the server stops.
        self.remembered: dict[str, str] = {}

    def now(self) -> datetime:
        return self._clock.now()

    def key(self, name: str) -> str:
        value = self._keys.get(name)
        if not value:
            raise NotConfigured(f"{name} is not set")
        return value

    def state(self, vendor: Vendor) -> State:
        if any(not self._keys.get(name) for name in vendor.needs):
            return "no_key"
        return self._states.get(vendor.key, "unused")

    @contextmanager
    def watched(self, gate: Callable[[Address], None]) -> Iterator[None]:
        """This thread's calls are shown to ``gate`` first. What it raises stops the call."""
        self._local.gate = gate
        try:
            yield
        finally:
            self._local.gate = None

    def asked(self) -> Address | None:
        """Where this thread's last call went."""
        address: Address | None = getattr(self._local, "asked", None)
        return address

    def heard(self, address: Address) -> int:
        """How often this address has answered anybody."""
        return self._heard.get(address, 0)

    def _hear(self, address: Address, by: int = 1) -> None:
        with self._lock:
            self._heard[address] = self._heard.get(address, 0) + by

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        with self._lock:
            self._closed = True
            client, self._client = self._client, None
        if client is not None:
            client.close()

    def get_json(
        self,
        vendor: Vendor,
        url: str,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
        *,
        limit: int = MAX_JSON,
        seconds: float = TOTAL_SECONDS,
        read_seconds: float | None = None,
    ) -> object:
        """``limit``, ``seconds``: the largest and slowest reply taken. ``read_seconds``:
        the longest wait for its next piece.
        """
        address = httpx2.URL(url)
        if params:
            address = address.copy_merge_params(params)
        sent = {"Accept": "application/json", **(headers or {})}
        content = self._call(
            vendor,
            "GET",
            address,
            sent,
            {},
            limit,
            seconds=seconds,
            read_seconds=read_seconds,
        )
        return self._json(vendor, content)

    def post_json(self, vendor: Vendor, url: str, body: object) -> object:
        return self._post(vendor, url, {}, json=body)

    def post_form(self, vendor: Vendor, url: str, form: Mapping[str, str]) -> object:
        """A form in the body, so that nothing in it is part of the address."""
        return self._post(vendor, url, {}, data=dict(form))

    def post_text(self, vendor: Vendor, url: str, text: str, headers: Mapping[str, str]) -> object:
        sent = {"Content-Type": "text/plain; charset=utf-8", **headers}
        return self._post(vendor, url, sent, content=text.encode("utf-8"))

    def _post(self, vendor: Vendor, url: str, headers: Mapping[str, str], **body: Any) -> object:
        sent = {"Accept": "application/json", **headers}
        reply = self._call(vendor, "POST", httpx2.URL(url), sent, body, MAX_JSON)
        return self._json(vendor, reply)

    def get_xml(
        self,
        vendor: Vendor,
        url: str,
        params: Mapping[str, str | int] | None = None,
        headers: Mapping[str, str] | None = None,
        *,
        queues: bool = False,
        reads: frozenset[int] = frozenset({200}),
    ) -> ElementTree.Element:
        """``queues``: a 202 is ``Queued``. ``reads``: the statuses whose reply is read."""
        address = httpx2.URL(url)
        if params:
            address = address.copy_merge_params(params)
        sent = {"Accept": "application/xml", **(headers or {})}
        content = self._call(vendor, "GET", address, sent, {}, MAX_JSON, queues=queues, reads=reads)
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise self._failed(vendor, "a reply that cannot be read", Unreadable) from None
        upper = text.upper()
        if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
            raise self._failed(vendor, "a reply that declares its own entities", Unreadable)
        try:
            # Safe here: with no DOCTYPE nothing can be declared, expanded or fetched.
            return ElementTree.fromstring(text)  # noqa: S314
        except (ElementTree.ParseError, ValueError):
            raise self._failed(vendor, "a reply that cannot be read", Unreadable) from None

    def token(self, vendor: Vendor, make: Callable[[], tuple[str, float]]) -> str:
        """The token held for a vendor, or a new one: ``make`` gives it and its seconds."""
        with self._token_lock:
            held = self._tokens.get(vendor.key)
            if held is None or self._clock.now().timestamp() >= held[1] - TOKEN_MARGIN:
                value, seconds = make()
                held = (value, self._clock.now().timestamp() + seconds)
                self._tokens[vendor.key] = held
            return held[0]

    def forget_token(self, vendor: Vendor) -> None:
        with self._token_lock:
            self._tokens.pop(vendor.key, None)

    def get_image(self, vendor: Vendor, url: str) -> bytes:
        try:
            address = httpx2.URL(url)
        except (httpx2.InvalidURL, ValueError):
            raise self._failed(vendor, "an unusable address") from None
        headers = {"Accept": "image/*"}
        return self._call(vendor, "GET", address, headers, {}, MAX_IMAGE, redirects=True)

    def _agent(self, vendor: Vendor) -> str:
        if vendor.contact_in_agent:
            return f"BowerShelf/{__version__} ( {self._contact or HOMEPAGE} )"
        return f"BowerShelf/{__version__} +{HOMEPAGE}"

    def _open(self) -> httpx2.Client:
        with self._lock:
            if self._closed:
                raise Failed("The server is stopping")
            if self._client is None:
                self._client = httpx2.Client(
                    transport=self._transport,
                    timeout=httpx2.Timeout(8.0, connect=5.0),
                    follow_redirects=False,
                    trust_env=False,
                )
            return self._client

    def _host(self, name: str) -> _Host:
        with self._lock:
            return self._hosts.setdefault(name, _Host())

    def _busy(self, vendor: Vendor, seconds: float) -> Busy:
        whole = max(1, math.ceil(seconds))
        self._states[vendor.key] = "busy"
        return Busy(f"{vendor.label} is busy. Try again in {whole} seconds", whole)

    def _used_up(self, vendor: Vendor, until: float) -> UsedUp:
        self._states[vendor.key] = "busy"
        whole = max(1, math.ceil(until - self._clock.now().timestamp()))
        return UsedUp(f"{vendor.label} is used up for today. You can still search by name", whole)

    def _count(self, vendor: Vendor, host: _Host, headers: httpx2.Headers) -> None:
        """Leave a host alone once it says that no calls are left."""
        if not vendor.remaining_header or headers.get(vendor.remaining_header, "").strip() != "0":
            return
        now = self._clock.now().timestamp()
        reset = headers.get(vendor.reset_header, "").strip()
        wait = float(UNREAD_RESET)
        if reset.isascii() and reset.isdecimal() and len(reset) <= 12 and int(reset) > now:
            wait = min(float(LONGEST_COUNT), int(reset) - now)
        with host.lock:
            host.blocked_until = now + wait
            host.used_up = True

    def _failed(self, vendor: Vendor, what: str, kind: type[Failed] = Failed) -> Failed:
        self._states[vendor.key] = "failed"
        logger.warning("Lookup with %s failed: %s", vendor.label, what)
        message = f"{vendor.label} could not be reached"
        return kind(message, vendor) if issubclass(kind, Unreachable) else kind(message)

    def trouble(self, vendor: Vendor) -> Trouble:
        """A reply that was read and says that something went wrong at the service."""
        self._states[vendor.key] = "failed"
        address = self.asked()
        if address is not None and address[0] == vendor.key:
            self._hear(address, -1)  # the reply that says so is no answer
        logger.warning("Lookup with %s failed: %s", vendor.label, "a problem of its own")
        return Trouble(f"{vendor.label} had a problem. Try again later", vendor)

    def _turn(self, vendor: Vendor, host: _Host, gap: float) -> None:
        """Wait for this host's turn, or refuse at once while it wants to be left alone."""
        with host.lock:
            now = self._clock.now().timestamp()
            if host.blocked_until > now:
                if host.used_up:
                    raise self._used_up(vendor, host.blocked_until)
                raise self._busy(vendor, host.blocked_until - now)
            host.used_up = False
            if host.next_at > now:
                self._sleep(host.next_at - now)
            host.next_at = self._clock.now().timestamp() + gap

    def _call(
        self,
        vendor: Vendor,
        method: str,
        address: httpx2.URL,
        headers: Mapping[str, str],
        body: Mapping[str, Any],
        limit: int,
        *,
        redirects: bool = False,
        queues: bool = False,
        reads: frozenset[int] = frozenset({200}),
        seconds: float = TOTAL_SECONDS,
        read_seconds: float | None = None,
    ) -> bytes:
        headers = {**headers, "User-Agent": self._agent(vendor)}
        deadline: float | None = None
        first = (vendor.key, address.host)
        self._local.asked = first
        gate = getattr(self._local, "gate", None)
        if gate is not None:
            gate(first)
        for _ in range(MAX_REDIRECTS + 1):
            client = self._open()
            gap = _gap(vendor, address.host)
            if (
                address.scheme != "https"
                or gap is None
                or address.userinfo
                or address.port is not None
            ):
                raise self._failed(vendor, "an address that is not theirs")
            host = self._host(address.host)
            self._turn(vendor, host, gap)
            if deadline is None:
                deadline = self._clock.now().timestamp() + seconds
            waits = (
                httpx2.USE_CLIENT_DEFAULT
                if read_seconds is None
                else httpx2.Timeout(8.0, connect=5.0, read=read_seconds)
            )
            request = client.build_request(method, address, headers=headers, timeout=waits, **body)
            try:
                reply = client.send(request, stream=True)
                try:
                    status = reply.status_code
                    if status in (200, 429):
                        self._count(vendor, host, reply.headers)
                    if status == 202 and queues:
                        host.strikes = 0
                        self._states[vendor.key] = "ok"
                        self._hear(first)
                        raise Queued(f"{vendor.label} is getting it ready")
                    if status in reads:
                        content = self._read(vendor, reply, limit, deadline)
                        host.strikes = 0
                        self._states[vendor.key] = "ok"
                        self._hear(first)
                        return content
                    if redirects and status in _REDIRECTS:
                        address = self._next(vendor, address, reply.headers.get("location"))
                        host.strikes = 0
                        continue
                    if status == 429 and host.used_up:
                        raise self._used_up(vendor, host.blocked_until)
                    if status < 500 and status != 429 and vendor.statuses.get(status) != "busy":
                        self._hear(first)
                    raise self._refusal(vendor, host, status, reply.headers.get("retry-after"))
                finally:
                    reply.close()
            except LookupProblem:
                raise
            except (httpx2.HTTPError, httpx2.StreamError, OSError) as error:
                raise self._failed(vendor, type(error).__name__, Unreachable) from None
        raise self._failed(vendor, "too many redirects")

    def _read(self, vendor: Vendor, reply: httpx2.Response, limit: int, deadline: float) -> bytes:
        def check() -> None:
            if self._closed:
                raise Failed("The server is stopping")
            if self._clock.now().timestamp() > deadline:
                raise self._failed(vendor, "a reply that took too long", Unreachable)

        reply.stream = _Watched(cast(httpx2.SyncByteStream, reply.stream), check)
        content = bytearray()
        for chunk in reply.iter_bytes(64 * 1024):
            content += chunk
            if len(content) > limit:
                raise self._failed(vendor, "a reply that is too large", Unreadable)
        return bytes(content)

    def _next(self, vendor: Vendor, address: httpx2.URL, location: str | None) -> httpx2.URL:
        if not location:
            raise self._failed(vendor, "a redirect to nowhere")
        try:
            following = address.join(location)
        except (httpx2.InvalidURL, ValueError):
            raise self._failed(vendor, "a redirect to an unusable address") from None
        # The archive documents plain http addresses. They are only ever asked for over https.
        return following.copy_with(scheme="https") if following.scheme == "http" else following

    def _refusal(
        self, vendor: Vendor, host: _Host, status: int, retry_after: str | None
    ) -> LookupProblem:
        if status == 404:
            self._states[vendor.key] = "ok"
            return NotFound(f"{vendor.label} has nothing like that")
        meant = vendor.statuses.get(status)
        if status in (401, 403) or meant == "refused":
            self._states[vendor.key] = "refused"
            logger.warning("Lookup with %s was refused: %d", vendor.label, status)
            return Refused(f"{vendor.label} did not accept the key")
        if status in (429, 503) or meant == "busy":
            with host.lock:
                host.strikes += 1
                wait = min(LONGEST_WAIT, vendor.first_wait * 2 ** min(host.strikes - 1, 10))
                asked = (retry_after or "").strip()
                if asked.isascii() and asked.isdecimal() and len(asked) <= 9:
                    wait = max(wait, min(int(asked), LONGEST_ASKED_WAIT))
                host.blocked_until = self._clock.now().timestamp() + wait
            logger.warning("Lookup with %s must wait: %d", vendor.label, status)
            return self._busy(vendor, wait)
        kind = Unreachable if status >= 500 else Failed
        return self._failed(vendor, f"status {status}", kind)

    def _json(self, vendor: Vendor, content: bytes) -> object:
        try:
            value = parse_json(content)
        except (ValueError, RecursionError):
            raise self._failed(vendor, "a reply that cannot be read") from None
        if not usable(value):
            raise self._failed(vendor, "a reply that cannot be stored")
        return value
