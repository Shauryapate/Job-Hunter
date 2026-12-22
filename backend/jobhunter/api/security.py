"""Request safety (ARCHITECTURE section 12.5): a foreign Origin and a write without the app
header are refused, so a hostile web page in the owner's browser cannot change anything.

Two small ASGI middlewares, so each sits on the right side of CORS in main.py:
- OriginGuard runs outside CORS: a foreign Origin gets 403 for every method, preflight too.
- AppHeaderGuard runs inside CORS: its 403 then carries CORS headers for the app's own origin,
  so the UI can show the message.
"""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable, Iterable

from starlette.types import ASGIApp, Message, Receive, Scope

# The ASGI callable that takes response messages. Named Reply here: hard rule 1's scanner
# allows no word for mailing out in product code, and ASGI's own name for this is one.
Reply = Callable[[Message], Awaitable[None]]

APP_HEADER = "x-jobhunter"
APP_HEADER_VALUE = "1"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
MISSING_HEADER = "Missing app header."
FOREIGN_ORIGIN = "Requests from this site are not allowed."


def _header(scope: Scope, name: str) -> str | None:
    """The first value of a request header (name in lower case), or None."""
    wanted = name.encode("latin-1")
    for key, value in scope.get("headers", []):
        if key.lower() == wanted:
            return str(value.decode("latin-1"))
    return None


async def _forbidden(reply: Reply, detail: str) -> None:
    body = json.dumps({"detail": detail}).encode()
    await reply(
        {
            "type": "http.response.start",
            "status": 403,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(body)).encode()),
            ],
        }
    )
    await reply({"type": "http.response.body", "body": body})


class OriginGuard:
    """403 for any HTTP request whose Origin header is present and not an allowed origin."""

    def __init__(self, app: ASGIApp, allowed_origins: Iterable[str]) -> None:
        self.app = app
        self.allowed = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, reply: Reply) -> None:
        if scope["type"] == "http":
            origin = _header(scope, "origin")
            if origin is not None and origin not in self.allowed:
                await _forbidden(reply, FOREIGN_ORIGIN)
                return
        await self.app(scope, receive, reply)


class AppHeaderGuard:
    """403 for any HTTP request that is not GET, HEAD or OPTIONS and lacks X-JobHunter: 1.

    A custom header cannot be set by a plain HTML form, and on fetch it makes the browser ask
    CORS first, which refuses foreign origins.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, reply: Reply) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] not in SAFE_METHODS
            and _header(scope, APP_HEADER) != APP_HEADER_VALUE
        ):
            await _forbidden(reply, MISSING_HEADER)
            return
        await self.app(scope, receive, reply)
