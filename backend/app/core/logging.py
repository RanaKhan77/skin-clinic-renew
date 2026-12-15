"""Request logging (TR-BE-18): request id, user id, method, route, status and time.

Never logs bodies, query strings or raw paths, which could hold patient names or numbers.
"""

import logging
import time
import uuid
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response

from app.core.request_context import set_request_id

log = logging.getLogger("app.request")


def configure_logging(level: str) -> None:
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s %(message)s")


def install_request_logging(app: FastAPI) -> None:
    @app.middleware("http")
    async def _log(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if 8 <= len(incoming) <= 40 and incoming.isalnum() else uuid.uuid4().hex
        set_request_id(request_id)
        started = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            route = request.scope.get("route")
            log.info(
                "request id=%s user=%s %s %s status=%s ms=%.0f",
                request_id,
                getattr(request.state, "user_id", "-"),
                request.method,
                getattr(route, "path", "<unmatched>"),
                status,
                (time.perf_counter() - started) * 1000,
            )
