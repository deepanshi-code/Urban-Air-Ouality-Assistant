"""
Urban Air Quality Assistant — Starlette ASGI application assembly.

REST API for live air-quality telemetry, scikit-learn winter-smog forecasting, indoor
mass-balance simulation, Gemini-powered guidance, per-household persistence, and the built
React single-page app. Designed to run as a single container on Google Cloud Run.

Route handlers live in `backend.api.routes`; this module wires middleware, lifespan hooks,
error handlers and the static SPA mount. ASGI entrypoint: `backend.main:app`.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.routing import BaseRoute, Mount
from starlette.staticfiles import StaticFiles

from backend.ai.gemini import start_warm_up
from backend.api.limits import chat_limiter, client_ip, general_limiter
from backend.api.routes import API_ROUTES
from backend.config import get_settings
from backend.errors import ApiError, api_error_handler, unhandled_error_handler
from backend.logging_config import configure_logging
from backend.security import SecurityHeadersMiddleware
from backend.services import storage
from backend.services.air_data import close_http_client

__all__ = ["app", "chat_limiter", "client_ip", "general_limiter", "storage"]

settings = get_settings()

DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"

routes: list[BaseRoute] = list(API_ROUTES)
if DIST_DIR.exists():
    routes.append(Mount("/", app=StaticFiles(directory=str(DIST_DIR), html=True), name="static"))


@asynccontextmanager
async def lifespan(_app: Starlette) -> AsyncIterator[None]:
    """Configure logging and the database on startup; close pooled HTTP connections on shutdown."""
    configure_logging()
    await run_in_threadpool(storage.init_db)
    # Pick a responsive Gemini model in the background so the first chat after a restart is fast.
    warmup = start_warm_up(settings)
    yield
    if warmup is not None and not warmup.done():
        warmup.cancel()
    await close_http_client()


middleware = [
    Middleware(SecurityHeadersMiddleware),
    Middleware(GZipMiddleware, minimum_size=1024),
]
if settings.allowed_origins:
    # Same-origin deployments need no CORS at all; only allow explicitly configured origins.
    middleware.append(
        Middleware(
            CORSMiddleware,
            allow_origins=list(settings.allowed_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type", "X-Client-Id"],
        )
    )

app = Starlette(
    debug=False,
    routes=routes,
    middleware=middleware,
    lifespan=lifespan,
    exception_handlers={ApiError: api_error_handler, Exception: unhandled_error_handler},
)
