"""
REST route handlers. Each handler validates its input (backend.validation), delegates to a
service, and returns JSON. All telemetry is fetched server-side, so client-supplied readings are
never trusted.
"""

from __future__ import annotations

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from backend.ai.briefing import generate_briefing
from backend.ai.gemini import discovered_models, discovery_note, genai_status, recent_attempts
from backend.ai.genai_engine import generate_assistant_response
from backend.ai.ml_model import ml_engine
from backend.api.limits import chat_limiter, general_limiter, rate_limited
from backend.config import APP_VERSION, get_settings
from backend.errors import ApiError
from backend.models import AirQualityData, HouseholdProfile
from backend.services import storage
from backend.services.air_data import fetch_air_quality, search_cities
from backend.services.cities import preset_names
from backend.services.compare import compare_cities
from backend.services.impact_engine import build_recommendations, run_what_if_simulation
from backend.services.moderation import ensure_not_duplicate
from backend.services.planner import build_day_plan
from backend.validation import (
    LocationQuery,
    clean_text,
    parse_city_list,
    parse_client_id,
    parse_location,
    parse_report_id,
    read_json,
    validate_chat,
    validate_choices,
    validate_language,
    validate_plan_activities,
    validate_profile,
    validate_report,
    validate_tracker_action,
)

settings = get_settings()


async def _air_data_for(location: LocationQuery) -> AirQualityData:
    return await fetch_air_quality(
        city=location.city or (None if location.lat is not None else "New Delhi"),
        lat=location.lat,
        lon=location.lon,
        country=location.country,
    )


async def _profile_for(client_id: str, override: object) -> HouseholdProfile:
    """Stored household profile with any validated per-request overrides applied."""
    stored = await run_in_threadpool(storage.get_profile, client_id)
    return {**stored, **validate_profile(override)}


async def health_endpoint(_request: Request) -> JSONResponse:
    """Liveness/readiness probe and feature flags for the UI."""
    return JSONResponse(
        {
            "status": "ok",
            "service": "Urban Air Quality Assistant API",
            "version": APP_VERSION,
            "ml_model_ready": True,
            "ml_r2": ml_engine.metrics.r2_score,
            "genai": {
                "enabled": settings.genai_enabled,
                "model": settings.gemini_model,
                "models_available": discovered_models(),
                "discovery": discovery_note(),
                "last_call": genai_status(),
                "recent_attempts": recent_attempts(),
            },
        }
    )


@rate_limited(general_limiter)
async def cities_search_endpoint(request: Request) -> JSONResponse:
    """Search cities by name (geocoder with curated fallback) and list the curated presets."""
    q = clean_text(request.query_params.get("q"), "q", 100)
    return JSONResponse({"cities": await search_cities(q), "presets": preset_names()})


@rate_limited(general_limiter)
async def air_quality_endpoint(request: Request) -> JSONResponse:
    """Telemetry, pollutants and the 24 h ML forecast for a city or coordinates."""
    location = parse_location(dict(request.query_params))
    return JSONResponse(await _air_data_for(location))


@rate_limited(general_limiter)
async def compare_endpoint(request: Request) -> JSONResponse:
    """Compare up to 8 cities (default: every curated preset), cleanest first."""
    names = parse_city_list(request.query_params.get("cities")) or preset_names()
    return JSONResponse(await compare_cities(names))


@rate_limited(general_limiter)
async def recommendations_endpoint(request: Request) -> JSONResponse:
    """Ranked, household-tailored recommendations with quantified impact."""
    body = await read_json(request, settings.max_body_bytes)
    client_id = parse_client_id(request.headers.get("x-client-id"))
    air_data = await _air_data_for(parse_location(body.get("location")))
    profile = await _profile_for(client_id, body.get("profile"))
    return JSONResponse(build_recommendations(air_data, profile))


@rate_limited(general_limiter)
async def plan_endpoint(request: Request) -> JSONResponse:
    """Schedule the household's activities into the cleanest forecast hours, with the dose each choice saves."""
    body = await read_json(request, settings.max_body_bytes)
    client_id = parse_client_id(request.headers.get("x-client-id"))
    activities = validate_plan_activities(body.get("activities"))
    location = parse_location(body.get("location"))
    profile = await _profile_for(client_id, body.get("profile"))
    air_data = await _air_data_for(location)
    return JSONResponse(build_day_plan(air_data, profile, activities))


@rate_limited(general_limiter)
async def briefing_endpoint(request: Request) -> JSONResponse:
    """Today's structured clean-air briefing (Gemini JSON or deterministic local fallback)."""
    body = await read_json(request, settings.max_body_bytes)
    client_id = parse_client_id(request.headers.get("x-client-id"))
    location = parse_location(body.get("location"))
    language = validate_language(body.get("language"))
    air_data = await _air_data_for(location)
    profile = await _profile_for(client_id, body.get("profile"))
    briefing = await generate_briefing(air_data, profile, language, location.cache_key, settings=settings)
    return JSONResponse(briefing)


@rate_limited(general_limiter)
async def what_if_endpoint(request: Request) -> JSONResponse:
    """Simulate indoor exposure, CO2e and savings for a set of household choices."""
    body = await read_json(request, settings.max_body_bytes)
    air_data = await _air_data_for(parse_location(body.get("location")))
    choices = validate_choices(body.get("choices"))
    return JSONResponse(run_what_if_simulation(air_data, choices))


@rate_limited(chat_limiter)
async def chat_endpoint(request: Request) -> JSONResponse:
    """Grounded assistant chat (Gemini when configured, local engine otherwise)."""
    body = await read_json(request, settings.max_body_bytes)
    client_id = parse_client_id(request.headers.get("x-client-id"))
    message, history = validate_chat(body)
    language = validate_language(body.get("language"))
    air_data = await _air_data_for(parse_location(body.get("location")))
    profile = await _profile_for(client_id, body.get("profile"))
    reply = await generate_assistant_response(
        message=message, air_data=air_data, profile=profile, history=history, settings=settings, language=language
    )
    return JSONResponse(reply)


async def ml_explain_endpoint(_request: Request) -> JSONResponse:
    """Model card: algorithm, metrics, feature importances and equations."""
    return JSONResponse(ml_engine.get_explainability_summary())


@rate_limited(general_limiter)
async def profile_endpoint(request: Request) -> JSONResponse:
    """GET or upsert (POST) this client's household profile."""
    client_id = parse_client_id(request.headers.get("x-client-id"))
    if request.method == "GET":
        return JSONResponse(await run_in_threadpool(storage.get_profile, client_id))
    profile = validate_profile(await read_json(request, settings.max_body_bytes))
    return JSONResponse(await run_in_threadpool(storage.save_profile, client_id, profile))


@rate_limited(general_limiter)
async def tracker_endpoint(request: Request) -> JSONResponse:
    """GET habit-tracker state, or toggle (POST) today's completion of an action."""
    client_id = parse_client_id(request.headers.get("x-client-id"))
    if request.method == "GET":
        return JSONResponse(await run_in_threadpool(storage.get_tracker_state, client_id))
    action = validate_tracker_action(await read_json(request, settings.max_body_bytes))
    return JSONResponse(await run_in_threadpool(storage.log_completed_action, client_id, action))


@rate_limited(general_limiter)
async def community_endpoint(request: Request) -> JSONResponse:
    """List (GET), create (POST) or upvote (POST action=upvote) community smog reports."""
    if request.method == "GET":
        city = clean_text(request.query_params.get("city"), "city", 100) or None
        return JSONResponse({"reports": await run_in_threadpool(storage.list_community_reports, city)})

    body = await read_json(request, settings.max_body_bytes)
    if body.get("action") == "upvote":
        client_id = parse_client_id(request.headers.get("x-client-id"))
        report_id = parse_report_id(body.get("report_id"))
        city = clean_text(body.get("city"), "city", 100) or None
        reports = await run_in_threadpool(storage.upvote_community_report, client_id, report_id, city)
        return JSONResponse({"reports": reports})

    report = validate_report(body)
    ensure_not_duplicate(report, await run_in_threadpool(storage.list_community_reports, report["city"]))
    return JSONResponse({"reports": await run_in_threadpool(storage.add_community_report, report)}, status_code=201)


async def api_not_found(_request: Request) -> JSONResponse:
    """JSON 404 for unknown /api paths (so they never fall through to the SPA)."""
    raise ApiError(404, "not_found", "Unknown API endpoint.")


API_ROUTES: list[Route] = [
    Route("/api/health", health_endpoint, methods=["GET"]),
    Route("/api/cities/search", cities_search_endpoint, methods=["GET"]),
    Route("/api/air-quality", air_quality_endpoint, methods=["GET"]),
    Route("/api/compare", compare_endpoint, methods=["GET"]),
    Route("/api/recommendations", recommendations_endpoint, methods=["POST"]),
    Route("/api/briefing", briefing_endpoint, methods=["POST"]),
    Route("/api/plan", plan_endpoint, methods=["POST"]),
    Route("/api/what-if", what_if_endpoint, methods=["POST"]),
    Route("/api/chat", chat_endpoint, methods=["POST"]),
    Route("/api/ml/explain", ml_explain_endpoint, methods=["GET"]),
    Route("/api/profile", profile_endpoint, methods=["GET", "POST"]),
    Route("/api/tracker", tracker_endpoint, methods=["GET", "POST"]),
    Route("/api/community/reports", community_endpoint, methods=["GET", "POST"]),
    Route("/api/{path:path}", api_not_found),
]
