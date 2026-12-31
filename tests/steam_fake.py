"""A pretend Steam, in the documented shape. Every account, game and number is invented.

The ids are below the range Steam gives to people.
"""

from typing import Any

import httpx2

from tests.conftest import FakeVendors

HOST = "api.steampowered.com"
OWNED = "/IPlayerService/GetOwnedGames/v1/"
NAME = "/ISteamUser/ResolveVanityURL/v1/"
ACCOUNT = "76561190000000001"
OTHER = "76561190000000002"
CUSTOM = "invented-player"
APP_KEY = "invented-steam-key"


def game(number: int, minutes: int | None = 0, played: int | None = None, **fields: Any) -> Any:
    made: dict[str, Any] = {"appid": number, "name": f"Invented Game {number}", **fields}
    if minutes is not None:
        made["playtime_forever"] = minutes
    if played is not None:
        made["rtime_last_played"] = played
    return made


def listing(*games: Any, count: int | None = None) -> dict[str, Any]:
    return {"response": {"game_count": len(games) if count is None else count, "games": [*games]}}


class Steam:
    """What it answers, and what it was asked."""

    def __init__(self, vendors: FakeVendors) -> None:
        # One reply for each account, and what a custom name stands for.
        self.libraries: dict[str, Any] = {ACCOUNT: listing(game(10), game(20, 90, 1_600_000_000))}
        self.names = {CUSTOM: ACCOUNT}
        self.status = 200
        self.header_refused = False
        self.calls: list[httpx2.Request] = []
        vendors.register("GET", HOST, OWNED, self._owned)
        vendors.register("GET", HOST, NAME, self._name)

    def _refused(self, request: httpx2.Request) -> httpx2.Response | None:
        self.calls.append(request)
        if self.status != 200:
            return httpx2.Response(self.status, text="Invented trouble")
        by_header = request.headers.get("x-webapi-key") == APP_KEY
        if by_header and not self.header_refused:
            return None
        if request.url.params.get("key") == APP_KEY:
            return None
        return httpx2.Response(401, text="Unauthorized")

    def _owned(self, request: httpx2.Request) -> httpx2.Response:
        if refused := self._refused(request):
            return refused
        found = self.libraries.get(request.url.params["steamid"], {"response": {}})
        if isinstance(found, bytes):
            return httpx2.Response(200, content=found)
        return httpx2.Response(200, json=found)

    def _name(self, request: httpx2.Request) -> httpx2.Response:
        if refused := self._refused(request):
            return refused
        number = self.names.get(request.url.params["vanityurl"])
        if number is None:
            return httpx2.Response(200, json={"response": {"success": 42, "message": "No match"}})
        return httpx2.Response(200, json={"response": {"success": 1, "steamid": number}})
