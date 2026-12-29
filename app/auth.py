"""ASGI middleware that requires the API key for the routes that change notes."""

import secrets
from collections.abc import Sequence

from pydantic import SecretStr
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Match
from starlette.types import ASGIApp, Receive, Scope, Send

READ_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


class ApiKeyMiddleware:
    """Answers 401 to a write request without the right `X-API-Key` header.

    A route dependency would run too late: FastAPI rejects a malformed body before it,
    and the body size limit answers 413 before any route is chosen. So this has to be
    the outermost middleware, which decides without reading the body.

    Protected is every request that one of `routes` answers with a method other than
    a reading one. The routes do the matching, so it cannot differ from the router's.
    """

    def __init__(self, app: ASGIApp, api_key: SecretStr, routes: Sequence[BaseRoute]) -> None:
        self.app = app
        self.api_key = api_key
        self.routes = routes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._is_write(scope) and not self._has_key(scope):
            response = JSONResponse({"detail": "Invalid or missing API key"}, status_code=401)
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)

    def _is_write(self, scope: Scope) -> bool:
        if scope["type"] != "http" or scope["method"] in READ_METHODS:
            return False
        return any(route.matches(scope)[0] == Match.FULL for route in self.routes)

    def _has_key(self, scope: Scope) -> bool:
        # Headers are decoded as Latin-1, so encoding restores the bytes that were sent.
        # `compare_digest` rejects non-ASCII text, but takes any bytes.
        sent = Headers(scope=scope).get("x-api-key", "").encode("latin-1")
        return secrets.compare_digest(sent, self.api_key.get_secret_value().encode())
