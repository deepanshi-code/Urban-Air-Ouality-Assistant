"""Per-client rate limiting for API handlers."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import Response

from backend.config import get_settings
from backend.errors import ApiError
from backend.security import RateLimiter

Handler = Callable[[Request], Awaitable[Response]]

general_limiter = RateLimiter(get_settings().rate_limit_per_minute)
chat_limiter = RateLimiter(get_settings().chat_rate_limit_per_minute)


def client_ip(request: Request) -> str:
    """
    Rate-limit identity. Google's front end *appends* the real client IP to X-Forwarded-For,
    so the right-most entry is trustworthy while left-most entries can be spoofed by callers.
    """
    forwarded = [part.strip() for part in request.headers.get("x-forwarded-for", "").split(",") if part.strip()]
    if forwarded:
        return forwarded[-1]
    return request.client.host if request.client else "unknown"


def rate_limited(limiter: RateLimiter) -> Callable[[Handler], Handler]:
    """Decorator rejecting a handler call with 429 once the caller exceeds the limiter's budget."""

    def decorator(handler: Handler) -> Handler:
        async def wrapped(request: Request) -> Response:
            if not limiter.allow(client_ip(request)):
                raise ApiError(429, "rate_limited", "Too many requests. Please wait a moment and try again.")
            return await handler(request)

        wrapped.__name__ = handler.__name__
        wrapped.__doc__ = handler.__doc__
        return wrapped

    return decorator
