"""
Daily clean-air briefing: Gemini structured JSON output with strict validation, falling back to
the deterministic local briefing. Results are cached per (location, profile, language) for
10 minutes so repeated dashboard loads do not spend model quota.
"""

from __future__ import annotations

import json
import logging
from typing import Any

from google.genai import types

from backend.ai import gemini
from backend.ai.local_engine import local_briefing, risk_level_for_aqi
from backend.ai.prompts import BRIEFING_RESPONSE_SCHEMA, build_briefing_instruction
from backend.config import Settings, get_settings
from backend.models import AirQualityData, Briefing, BriefingAction, HouseholdProfile, Language
from backend.services.cache import TTLCache
from backend.services.profiles import profile_fingerprint

logger = logging.getLogger("uaqa.briefing")

BRIEFING_TTL_SECONDS = 600
BRIEFING_PROMPT = "Prepare today's clean-air briefing for this household as JSON."
RISK_LEVELS = ("low", "moderate", "high", "severe")
MIN_ACTIONS, MAX_ACTIONS = 3, 4

# Upper bounds on model-written text; anything longer is treated as an invalid response.
_LIMITS = {"headline": 200, "summary": 900, "title": 140, "when": 80, "why": 400, "impact": 400}

# Local fallbacks are cached only briefly: if Gemini was momentarily unavailable, visitors should get
# the Gemini briefing again within a minute instead of being pinned to the fallback for ten.
FALLBACK_TTL_SECONDS = 60
_cache: TTLCache[Briefing] = TTLCache(ttl_seconds=BRIEFING_TTL_SECONDS)
_fallback_cache: TTLCache[Briefing] = TTLCache(ttl_seconds=FALLBACK_TTL_SECONDS)


def clear_cache() -> None:
    """Drop all cached briefings."""
    _cache.clear()
    _fallback_cache.clear()


def briefing_cache_key(location_key: str, profile: HouseholdProfile, language: Language) -> str:
    """Cache key from the location key, a hash of the resolved profile, and the language."""
    return f"{location_key}|{profile_fingerprint(profile)}|{language}"


def _text(value: Any, field: str) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or len(text) > _LIMITS[field]:
        return None
    return text


def _parse_action(raw: Any) -> BriefingAction | None:
    if not isinstance(raw, dict):
        return None
    title, when = _text(raw.get("title"), "title"), _text(raw.get("when"), "when")
    why, impact = _text(raw.get("why"), "why"), _text(raw.get("impact"), "impact")
    if title is None or when is None or why is None or impact is None:
        return None
    return {"title": title, "when": when, "why": why, "impact": impact}


def parse_briefing_json(text: str) -> tuple[str, str, list[BriefingAction]] | None:
    """
    Validate a model's JSON briefing. Returns (headline, summary, actions) or None if the JSON is
    malformed, a field is missing/mistyped/empty/too long, risk_level is outside the enum, or the
    action count is not 3-4.
    """
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or data.get("risk_level") not in RISK_LEVELS:
        return None
    headline, summary = _text(data.get("headline"), "headline"), _text(data.get("summary"), "summary")
    raw_actions = data.get("actions")
    if headline is None or summary is None or not isinstance(raw_actions, list):
        return None
    if not MIN_ACTIONS <= len(raw_actions) <= MAX_ACTIONS:
        return None
    actions = [_parse_action(a) for a in raw_actions]
    valid = [a for a in actions if a is not None]
    if len(valid) != len(actions):
        return None
    return headline, summary, valid


async def _gemini_briefing(
    air_data: AirQualityData, profile: HouseholdProfile, language: Language, settings: Settings
) -> Briefing | None:
    client = gemini.get_genai_client(settings)
    if client is None:
        return None
    config = types.GenerateContentConfig(
        system_instruction=build_briefing_instruction(air_data, profile, language),
        temperature=0.3,
        max_output_tokens=2048,
        safety_settings=gemini.SAFETY_SETTINGS,
        response_mime_type="application/json",
        response_json_schema=BRIEFING_RESPONSE_SCHEMA,
    )
    contents = [types.Content(role="user", parts=[types.Part.from_text(text=BRIEFING_PROMPT)])]
    result = await gemini.generate_text(client, contents, config, settings)
    if result is None:
        return None
    parsed = parse_briefing_json(result.text)
    if parsed is None:
        logger.warning("Gemini (%s) returned an invalid briefing shape; using local briefing.", result.model)
        gemini.record_status("degraded", "invalid_response", result.model)
        return None
    headline, summary, actions = parsed
    return {
        "generated_by": "gemini",
        "engine": f"Google Gemini ({result.model}) structured briefing grounded on live telemetry + ML forecast",
        "language": language,
        "headline": headline,
        "summary": summary,
        # Risk is a safety signal: always derived from measured AQI, never from model text.
        "risk_level": risk_level_for_aqi(air_data["current"]["us_aqi"]),
        "actions": actions,
    }


async def generate_briefing(
    air_data: AirQualityData,
    profile: HouseholdProfile,
    language: Language,
    location_key: str,
    settings: Settings | None = None,
) -> Briefing:
    """
    Return today's briefing: Gemini when configured and valid (cached 10 minutes), else the local
    briefing (cached 1 minute, so a brief Gemini outage doesn't stick).
    """
    key = briefing_cache_key(location_key, profile, language)
    cached = _cache.get(key) or _fallback_cache.get(key)
    if cached is not None:
        return cached
    settings = settings or get_settings()
    gemini_briefing = await _gemini_briefing(air_data, profile, language, settings)
    if gemini_briefing is not None:
        _cache.set(key, gemini_briefing)
        return gemini_briefing
    briefing = local_briefing(air_data, profile, language)
    _fallback_cache.set(key, briefing)
    return briefing
