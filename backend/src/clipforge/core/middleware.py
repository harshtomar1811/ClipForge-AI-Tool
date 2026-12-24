"""Checks and logging around every request."""

import logging
import re
import time
import uuid

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from clipforge.core.errors import error_response
from clipforge.core.logging import request_id_var

logger = logging.getLogger("clipforge.request")

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9\-]{8,64}$")
# Polled every few seconds, so logged only at DEBUG level.
_QUIET_PATHS = ("/api/v1/health", "/api/v1/system", "/api/v1/jobs")


class RequestContextMiddleware:
    """Give each request an ID, and log its result and duration."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        supplied = Headers(scope=scope).get("x-request-id", "")
        request_id = supplied if _VALID_REQUEST_ID.match(supplied) else uuid.uuid4().hex
        context = request_id_var.set(request_id)
        started = time.perf_counter()
        status = 500

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)["X-Request-ID"] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            quiet = (
                scope["method"] == "GET" and status < 400 and scope["path"].startswith(_QUIET_PATHS)
            )
            logger.log(
                logging.DEBUG if quiet else logging.INFO,
                "%s %s -> %s",
                scope["method"],
                scope["path"],
                status,
                extra={"duration_ms": round((time.perf_counter() - started) * 1000, 1)},
            )
            request_id_var.reset(context)


class LocalOnlyMiddleware:
    """Answer only this computer, and only the ClipForge page.

    Websites you visit can make your browser send requests to 127.0.0.1. Two
    checks stop them:

    - Host: a website can point its own name at 127.0.0.1. The Host header then
      still holds that name, so any name except localhost is refused.
    - Origin: browsers add this header to every request that changes data. It
      names the page that sent the request, and only our own page is accepted.
    """

    def __init__(
        self, app: ASGIApp, allowed_hosts: frozenset[str], allowed_origins: frozenset[str]
    ) -> None:
        self.app = app
        self.allowed_hosts = allowed_hosts
        self.allowed_origins = allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and (problem := self._find_problem(scope)):
            code, message = problem
            await error_response(403, code, message)(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _find_problem(self, scope: Scope) -> tuple[str, str] | None:
        headers = Headers(scope=scope)
        host = headers.get("host", "").rsplit(":", 1)[0]
        if host not in self.allowed_hosts:
            logger.warning("Refused an unknown host name", extra={"host": host[:100]})
            return "host_not_allowed", "ClipForge only answers this computer."
        origin = headers.get("origin")
        if (
            scope["method"] not in _SAFE_METHODS
            and origin is not None
            and origin not in self.allowed_origins
        ):
            logger.warning("Refused a request from another website", extra={"origin": origin[:200]})
            return "origin_not_allowed", "This request did not come from ClipForge."
        return None
