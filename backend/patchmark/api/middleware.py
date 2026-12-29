"""One request: its ID, its log record, its headers, and a refusal of changes that
another website's page tries to make."""

import logging
import time
from collections.abc import Collection
from uuid import uuid4

from starlette.datastructures import Headers, MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from patchmark.api.errors import error_response
from patchmark.core.logging import log_context

logger = logging.getLogger(__name__)

_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


class RequestMiddleware:
    def __init__(self, app: ASGIApp, allowed_origins: Collection[str]) -> None:
        self._app = app
        self._allowed_origins = frozenset(allowed_origins)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        request_id = uuid4().hex
        started = time.perf_counter()
        status: int | None = None

        async def send_with_headers(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in _HEADERS.items():
                    headers.setdefault(name, value)
            await send(message)

        with log_context(request_id=request_id):
            try:
                if self._is_foreign_change(scope):
                    refusal = error_response(403, "forbidden", "this origin may not make changes")
                    await refusal(scope, receive, send_with_headers)
                else:
                    await self._app(scope, receive, send_with_headers)
            except Exception:
                logger.exception("request failed")
                if status is not None:
                    raise  # Too late for an error response.
                failure = error_response(
                    500, "internal_error", "something went wrong", {"request_id": request_id}
                )
                await failure(scope, receive, send_with_headers)
            finally:
                # Without the query string, which can hold search terms.
                logger.info(
                    "request",
                    extra={
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status,
                        "duration_ms": round((time.perf_counter() - started) * 1000),
                    },
                )

    def _is_foreign_change(self, scope: Scope) -> bool:
        """Browsers always send Origin with a cross-site change; other clients need not."""
        headers = Headers(scope=scope)
        origin = headers.get("origin")
        if scope["method"] in _SAFE_METHODS or origin is None:
            return False
        own = f"{scope['scheme']}://{headers.get('host', '')}"
        return origin != own and origin not in self._allowed_origins
