"""One error shape for the whole API.

Every failed request returns the same structure:

    {"error": {"code", "message", "details", "request_id"}}

`code` is for programs and never changes. `message` is for people.
"""

import logging
from collections.abc import Mapping
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from clipforge.core.logging import request_id_var

logger = logging.getLogger(__name__)


class AppError(Exception):
    """A problem we expect and can explain to the user."""

    status = HTTPStatus.BAD_REQUEST
    code = "bad_request"

    def __init__(self, message: str, *, details: Mapping[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.details = dict(details or {})


class NotFoundError(AppError):
    status = HTTPStatus.NOT_FOUND
    code = "not_found"


class ConflictError(AppError):
    status = HTTPStatus.CONFLICT
    code = "conflict"


class QueueUnavailableError(AppError):
    status = HTTPStatus.SERVICE_UNAVAILABLE
    code = "queue_unavailable"


def error_response(
    status: int,
    code: str,
    message: str,
    details: Any = None,
    headers: Mapping[str, str] | None = None,
) -> JSONResponse:
    """Build the standard error body."""
    return JSONResponse(
        status_code=status,
        headers=dict(headers) if headers else None,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": jsonable_encoder(details or {}),
                "request_id": request_id_var.get(),
            }
        },
    )


async def _handle_app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)  # noqa: S101 - FastAPI passes the registered type
    if exc.status >= HTTPStatus.INTERNAL_SERVER_ERROR:
        logger.error(exc.message, extra={"code": exc.code, "details": exc.details})
    return error_response(exc.status, exc.code, exc.message, exc.details)


async def _handle_validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)  # noqa: S101
    fields = [
        {
            # "body.duration_seconds" is easier to read than ("body", "duration_seconds").
            "field": ".".join(str(part) for part in error["loc"]),
            "message": error["msg"],
        }
        for error in exc.errors()
    ]
    return error_response(
        HTTPStatus.UNPROCESSABLE_ENTITY,
        "validation_failed",
        "Some values in the request are missing or not allowed.",
        {"fields": fields},
    )


async def _handle_http_exception(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)  # noqa: S101
    phrase = HTTPStatus(exc.status_code).phrase
    return error_response(
        exc.status_code,
        phrase.lower().replace(" ", "_"),
        str(exc.detail) or phrase,
        headers=exc.headers,
    )


async def _handle_unexpected(_: Request, exc: Exception) -> JSONResponse:
    # The full error goes to the log. The browser gets only a request ID, which
    # is enough to find that log entry.
    logger.exception("Unexpected error", exc_info=exc)
    return error_response(
        HTTPStatus.INTERNAL_SERVER_ERROR,
        "internal_error",
        "Something went wrong on the server. The log has the details for this request ID.",
    )


def register_error_handlers(app: FastAPI) -> None:
    """Attach every handler to the application."""
    app.add_exception_handler(AppError, _handle_app_error)
    app.add_exception_handler(RequestValidationError, _handle_validation_error)
    app.add_exception_handler(StarletteHTTPException, _handle_http_exception)
    app.add_exception_handler(Exception, _handle_unexpected)
