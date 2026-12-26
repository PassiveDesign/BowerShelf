"""Security and caching headers on every reply. A pure ASGI middleware, outermost."""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_ALWAYS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' blob:; style-src 'self'; object-src 'none';"
        " base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}
_FOREVER = "public, max-age=31536000, immutable"


def _caching(path: str, status: int, content_type: str) -> str:
    if path.startswith("/api/"):
        return "no-store"
    # Built files carry a hash in their name. A miss, or the page given instead, must not stick.
    if path.startswith("/assets/") and status < 400 and not content_type.startswith("text/html"):
        return _FOREVER
    return "no-cache"


class SecurityHeaders:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def add(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in _ALWAYS.items():
                    headers[name] = value
                if "cache-control" not in headers:
                    headers["Cache-Control"] = _caching(
                        scope["path"], message["status"], headers.get("content-type", "")
                    )
            await send(message)

        await self.app(scope, receive, add)
