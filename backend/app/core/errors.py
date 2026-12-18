"""One error format for every response (TR-BE-03).

{"error": {"code": "<stable code>", "message": "<readable>", "field": "<field or null>",
           "request_id": "<id>"}}

An error that the screen must act on may add ``details`` (for example the possible duplicates of a
refused registration); the key is present only then.

No stack traces or internal names reach the screen.
"""

import logging
import traceback

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm.exc import StaleDataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import current_request_id

log = logging.getLogger("app.errors")


class AppError(Exception):
    status_code = 400
    code = "bad_request"

    def __init__(
        self,
        message: str,
        *,
        field: str | None = None,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, object] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.field = field
        self.details = details
        if code:
            self.code = code
        if status_code:
            self.status_code = status_code


class NotSignedIn(AppError):
    status_code = 401
    code = "not_signed_in"


class Forbidden(AppError):
    status_code = 403
    code = "forbidden"


class NotFound(AppError):
    status_code = 404
    code = "not_found"


class Conflict(AppError):
    status_code = 409
    code = "conflict"


class TooManyRequests(AppError):
    status_code = 429
    code = "too_many_requests"


def error_body(
    code: str, message: str, field: str | None = None, details: dict[str, object] | None = None
) -> dict[str, object]:
    error: dict[str, object] = {
        "code": code, "message": message, "field": field, "request_id": current_request_id()
    }  # fmt: skip
    if details is not None:
        error["details"] = details
    return {"error": error}


def _database_error_in(exc: BaseException) -> DBAPIError | None:
    """The database error that raised ``exc`` or is chained to it, if any."""
    seen: set[int] = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        if isinstance(current, DBAPIError):
            return current
        seen.add(id(current))
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
    return None


def _log_unexpected(exc: Exception) -> None:
    """Log a server fault. A database error is logged by its class, its SQLSTATE and where it was
    raised, never by its text: the server's own message can quote a value (a unique violation's
    DETAIL, a failed cast), and the parameters can carry a name or a mobile (Verify R2)."""
    database = _database_error_in(exc)
    if database is None:
        log.exception("unexpected error", exc_info=exc)
        return
    orig = database.orig
    sqlstate = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    log.error(
        "database error %s (%s), SQLSTATE %s\n%s",
        type(database).__name__,
        type(orig).__name__ if orig is not None else "-",
        sqlstate or "-",
        "".join(traceback.format_tb(database.__traceback__)),
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            jsonable_encoder(error_body(exc.code, exc.message, exc.field, exc.details)),
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        first = exc.errors()[0] if exc.errors() else {}
        loc = [str(p) for p in first.get("loc", ()) if p not in ("body", "query", "path", "header")]
        return JSONResponse(
            error_body("validation_error", str(first.get("msg", "Invalid input")), ".".join(loc) or None),
            status_code=422,
        )

    @app.exception_handler(StaleDataError)
    async def _stale(_: Request, __: StaleDataError) -> JSONResponse:
        return JSONResponse(
            error_body("stale_record", "This record was changed by someone else. Reload it and try again."),
            status_code=409,
        )

    @app.exception_handler(DBAPIError)
    async def _database(request: Request, exc: DBAPIError) -> JSONResponse:
        # A number past its column's range (SQLSTATE 22003, for example an id in a body beyond the
        # bigint range) is the caller's value, not a server fault (Verify R5). The database's text,
        # which carries the value, is never shown.
        if getattr(exc.orig, "sqlstate", None) == "22003":
            return JSONResponse(
                error_body("out_of_range", "A number in the request is out of range."), status_code=422
            )
        return await _unexpected(request, exc)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        message = "Not found" if exc.status_code == 404 else str(exc.detail)
        return JSONResponse(error_body(code, message), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def _unexpected(_: Request, exc: Exception) -> JSONResponse:
        _log_unexpected(exc)
        return JSONResponse(
            error_body("server_error", "Something went wrong. Please try again."), status_code=500
        )
