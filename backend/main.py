"""
Urban Air Quality Assistant — Starlette ASGI application.

REST API for live air-quality telemetry, scikit-learn winter-smog forecasting, indoor
mass-balance simulation, Gemini-powered guidance, per-household persistence, and the built
React single-page app. Designed to run as a single container on Google Cloud Run.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from backend.ai.genai_engine import genai_status, generate_assistant_response
from backend.ai.ml_model import ml_engine
from backend.config import APP_VERSION, get_settings
from backend.errors import ApiError, api_error_handler, unhandled_error_handler
from backend.logging_config import configure_logging
from backend.security import RateLimiter, SecurityHeadersMiddleware
from backend.services import storage
from backend.services.air_data import CURATED_CITIES, close_http_client, fetch_air_quality, search_cities
from backend.services.impact_engine import build_recommendations, run_what_if_simulation
from backend.validation import (
    LocationQuery,
    clean_text,
    parse_client_id,
    parse_float,
    parse_location,
    read_json,
    validate_chat,
    validate_choices,
    validate_profile,
    validate_report,
    validate_tracker_action,
)

settings = get_settings()
general_limiter = RateLimiter(settings.rate_limit_per_minute)
chat_limiter = RateLimiter(settings.chat_rate_limit_per_minute)

Handler = Callable[[Request], Awaitable[Response]]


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
    def decorator(handler: Handler) -> Handler:
        async def wrapped(request: Request) -> Response:
            if not limiter.allow(client_ip(request)):
                raise ApiError(429, "rate_limited", "Too many requests. Please wait a moment and try again.")
            return await handler(request)

        wrapped.__name__ = handler.__name__
        wrapped.__doc__ = handler.__doc__
        return wrapped

    return decorator


async def _air_data_for(location: LocationQuery) -> dict[str, Any]:
    return await fetch_air_quality(
        city=location.city or (None if location.lat is not None else "New Delhi"),
        lat=location.lat,
        lon=location.lon,
        country=location.country,
    )


# --------------------------------------------------------------------------- endpoints


async def health_endpoint(_request: Request) -> JSONResponse:
    """Liveness/readiness probe and feature flags for the UI."""
    return JSONResponse(
        {
            "status": "ok",
            "service": "Urban Air Quality Assistant API",
            "version": APP_VERSION,
            "ml_model_ready": True,
            "ml_r2": ml_engine.metrics.r2_score,
            "genai": {"enabled": settings.genai_enabled, "model": settings.gemini_model, "last_call": genai_status()},
        }
    )


@rate_limited(general_limiter)
async def cities_search_endpoint(request: Request) -> JSONResponse:
    q = clean_text(request.query_params.get("q"), "q", 100)
    results = await search_cities(q)
    return JSONResponse({"cities": results, "presets": [c["name"] for c in CURATED_CITIES]})


@rate_limited(general_limiter)
async def air_quality_endpoint(request: Request) -> JSONResponse:
    location = parse_location(dict(request.query_params))
    return JSONResponse(await _air_data_for(location))


@rate_limited(general_limiter)
async def recommendations_endpoint(request: Request) -> JSONResponse:
    body = await read_json(request, settings.max_body_bytes)
    client_id = parse_client_id(request.headers.get("x-client-id"))
    air_data = await _air_data_for(parse_location(body.get("location")))
    stored = await run_in_threadpool(storage.get_profile, client_id)
    profile = {**stored, **validate_profile(body.get("profile"))}
    return JSONResponse(build_recommendations(air_data, profile))


@rate_limited(general_limiter)
async def what_if_endpoint(request: Request) -> JSONResponse:
    body = await read_json(request, settings.max_body_bytes)
    air_data = await _air_data_for(parse_location(body.get("location")))
    choices = validate_choices(body.get("choices"))
    return JSONResponse(run_what_if_simulation(air_data, choices))


@rate_limited(chat_limiter)
async def chat_endpoint(request: Request) -> JSONResponse:
    body = await read_json(request, settings.max_body_bytes)
    client_id = parse_client_id(request.headers.get("x-client-id"))
    message, history = validate_chat(body)
    air_data = await _air_data_for(parse_location(body.get("location")))
    stored = await run_in_threadpool(storage.get_profile, client_id)
    profile = {**stored, **validate_profile(body.get("profile"))}
    reply = await generate_assistant_response(
        message=message, air_data=air_data, profile=profile, history=history, settings=settings
    )
    return JSONResponse(reply)


async def ml_explain_endpoint(_request: Request) -> JSONResponse:
    return JSONResponse(ml_engine.get_explainability_summary())


@rate_limited(general_limiter)
async def profile_endpoint(request: Request) -> JSONResponse:
    client_id = parse_client_id(request.headers.get("x-client-id"))
    if request.method == "GET":
        return JSONResponse(await run_in_threadpool(storage.get_profile, client_id))
    profile = validate_profile(await read_json(request, settings.max_body_bytes))
    return JSONResponse(await run_in_threadpool(storage.save_profile, client_id, profile))


@rate_limited(general_limiter)
async def tracker_endpoint(request: Request) -> JSONResponse:
    client_id = parse_client_id(request.headers.get("x-client-id"))
    if request.method == "GET":
        return JSONResponse(await run_in_threadpool(storage.get_tracker_state, client_id))
    action = validate_tracker_action(await read_json(request, settings.max_body_bytes))
    return JSONResponse(await run_in_threadpool(storage.log_completed_action, client_id, action))


@rate_limited(general_limiter)
async def community_endpoint(request: Request) -> JSONResponse:
    if request.method == "GET":
        city = clean_text(request.query_params.get("city"), "city", 100) or None
        return JSONResponse({"reports": await run_in_threadpool(storage.list_community_reports, city)})

    body = await read_json(request, settings.max_body_bytes)
    if body.get("action") == "upvote":
        client_id = parse_client_id(request.headers.get("x-client-id"))
        report_id = parse_float(body.get("report_id"), "report_id", 1, 2**31 - 1)
        if report_id is None:
            raise ApiError(422, "missing_field", "'report_id' is required.")
        city = clean_text(body.get("city"), "city", 100) or None
        reports = await run_in_threadpool(storage.upvote_community_report, client_id, int(report_id), city)
        return JSONResponse({"reports": reports})

    report = validate_report(body)
    return JSONResponse({"reports": await run_in_threadpool(storage.add_community_report, report)}, status_code=201)


async def api_not_found(_request: Request) -> JSONResponse:
    raise ApiError(404, "not_found", "Unknown API endpoint.")


# --------------------------------------------------------------------------- app

routes: list[Route | Mount] = [
    Route("/api/health", health_endpoint, methods=["GET"]),
    Route("/api/cities/search", cities_search_endpoint, methods=["GET"]),
    Route("/api/air-quality", air_quality_endpoint, methods=["GET"]),
    Route("/api/recommendations", recommendations_endpoint, methods=["POST"]),
    Route("/api/what-if", what_if_endpoint, methods=["POST"]),
    Route("/api/chat", chat_endpoint, methods=["POST"]),
    Route("/api/ml/explain", ml_explain_endpoint, methods=["GET"]),
    Route("/api/profile", profile_endpoint, methods=["GET", "POST"]),
    Route("/api/tracker", tracker_endpoint, methods=["GET", "POST"]),
    Route("/api/community/reports", community_endpoint, methods=["GET", "POST"]),
    Route("/api/{path:path}", api_not_found),
]

DIST_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if DIST_DIR.exists():
    routes.append(Mount("/", app=StaticFiles(directory=str(DIST_DIR), html=True), name="static"))


@asynccontextmanager
async def lifespan(_app: Starlette) -> AsyncIterator[None]:
    configure_logging()
    await run_in_threadpool(storage.init_db)
    yield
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
