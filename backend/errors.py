"""Uniform API error type and JSON error envelope: {"error": {"code", "message"}}."""

from __future__ import annotations

import logging

from starlette.requests import Request
from starlette.responses import JSONResponse

logger = logging.getLogger("uaqa.errors")


class ApiError(Exception):
    """An expected, client-facing error with a stable machine-readable code."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JSONResponse:
    """Build the uniform JSON error envelope."""
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


async def api_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Render an expected ApiError with its status and stable code."""
    if not isinstance(exc, ApiError):  # pragma: no cover - registered only for ApiError
        return await unhandled_error_handler(_request, exc)
    return error_response(exc.status, exc.code, exc.message)


async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    """Log an unexpected error server-side and return a generic 500 without internals."""
    # Log full detail server-side; never leak stack traces or internals to clients.
    logger.exception("Unhandled error on %s %s", request.method, request.url.path, exc_info=exc)
    return error_response(500, "internal_error", "Something went wrong. Please try again.")
