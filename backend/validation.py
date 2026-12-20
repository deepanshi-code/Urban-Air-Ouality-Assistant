"""
Strict input validation for every API boundary.

Design rules:
- Allow-list fields and enum values; silently drop unknown keys.
- Bound every string length and every number range.
- Strip control characters so stored text cannot smuggle terminal/log escapes.
- Raise ApiError(422) with a precise, human-readable message on invalid input.
"""

from __future__ import annotations

import json
import math
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from starlette.requests import Request

from backend.errors import ApiError
from backend.models import (
    ChatRole,
    ChatTurn,
    HouseholdProfile,
    Language,
    PlanActivityRequest,
    ReportInput,
    TrackerAction,
    WhatIfChoices,
)
from backend.services.moderation import moderate_report
from backend.services.planner import ACTIVITY_IDS

_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

COMMUTE_MODES = ("car", "metro", "bike_walk", "wfh")
COOKING_FUELS = ("gas", "induction", "electric_hood", "biomass")
HOME_TYPES = ("apartment", "house")
BUDGET_TIERS = ("low", "moderate", "flexible")
PURIFIER_MODES = ("none", "diy_box", "hepa_13")
WINDOW_HABITS = ("always_open", "sealed_peak", "smart_window")
MASK_TYPES = ("none", "surgical", "n95")
REPORT_TYPES = ("Leaf / Waste Burning", "Traffic Bottleneck", "Construction Dust", "Clean-Air Pocket")
SEVERITIES = ("High", "Medium", "Low")
CHAT_ROLES = ("user", "assistant")
LANGUAGES = ("en", "hi")

MAX_MESSAGE_CHARS = 1000
MAX_HISTORY_TURNS = 8
MAX_HISTORY_CHARS = 2000
MAX_COMPARE_CITIES = 8
MAX_CITY_CHARS = 100
MAX_REPORT_ID = 2**53 - 1
"""Largest safe JavaScript integer: Firestore report ids are microsecond timestamps (~1.7e15)."""


def clean_text(value: Any, field: str, max_len: int, *, required: bool = False, default: str = "") -> str:
    """Coerce to a trimmed, control-character-free string bounded by max_len."""
    if value is None:
        value = ""
    if not isinstance(value, (str, int, float)):
        raise ApiError(422, "invalid_field", f"'{field}' must be text.")
    text = _CONTROL_CHARS.sub("", str(value)).strip()
    if required and not text:
        raise ApiError(422, "missing_field", f"'{field}' is required.")
    if len(text) > max_len:
        raise ApiError(422, "field_too_long", f"'{field}' must be at most {max_len} characters.")
    return text or default


def parse_float(value: Any, field: str, lo: float, hi: float) -> float | None:
    """Parse an optional finite number within [lo, hi]; blank/None yields None."""
    if value is None or value == "":
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        raise ApiError(422, "invalid_number", f"'{field}' must be a number.") from None
    if not math.isfinite(num) or not lo <= num <= hi:
        raise ApiError(422, "out_of_range", f"'{field}' must be between {lo} and {hi}.")
    return num


def parse_enum(value: Any, field: str, allowed: tuple[str, ...], default: str) -> str:
    """Return value if it is one of the allowed strings, the default if blank, else raise 422."""
    if value is None or value == "":
        return default
    if value not in allowed:
        raise ApiError(422, "invalid_choice", f"'{field}' must be one of: {', '.join(allowed)}.")
    return str(value)


def parse_bool(value: Any, field: str, default: bool) -> bool:
    """Accept only real JSON booleans; None yields the default."""
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    raise ApiError(422, "invalid_field", f"'{field}' must be true or false.")


@dataclass(frozen=True)
class LocationQuery:
    """A validated location: a city name and/or a lat/lon pair."""

    city: str | None = None
    lat: float | None = None
    lon: float | None = None
    country: str | None = None

    @property
    def cache_key(self) -> str:
        """Stable key identifying this location for response caches."""
        if self.lat is not None and self.lon is not None:
            return f"geo:{self.lat:.2f},{self.lon:.2f}"
        return f"city:{(self.city or '').lower()}"


def parse_location(raw: Mapping[str, Any] | None) -> LocationQuery:
    """Validate a location from query params or a JSON body; lat/lon must come as a pair."""
    raw = raw or {}
    if not isinstance(raw, Mapping):
        raise ApiError(422, "invalid_field", "'location' must be an object.")
    city = clean_text(raw.get("city"), "city", 100) or None
    country = clean_text(raw.get("country"), "country", 100) or None
    lat = parse_float(raw.get("lat"), "lat", -90.0, 90.0)
    lon = parse_float(raw.get("lon"), "lon", -180.0, 180.0)
    if (lat is None) != (lon is None):
        raise ApiError(422, "invalid_location", "Provide both 'lat' and 'lon', or neither.")
    return LocationQuery(city=city, lat=lat, lon=lon, country=country)


def validate_profile(raw: Any) -> HouseholdProfile:
    """Return a fully-typed household profile containing only allow-listed keys."""
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ApiError(422, "invalid_field", "'profile' must be an object.")
    out: HouseholdProfile = {}
    if "household_name" in raw:
        out["household_name"] = clean_text(raw["household_name"], "household_name", 60, default="My Household")
    if "household_size" in raw:
        size = parse_float(raw["household_size"], "household_size", 1, 20)
        out["household_size"] = int(size) if size is not None else 1
    if "has_children" in raw:
        out["has_children"] = parse_bool(raw["has_children"], "has_children", False)
    if "has_elderly" in raw:
        out["has_elderly"] = parse_bool(raw["has_elderly"], "has_elderly", False)
    if "has_asthma" in raw:
        out["has_asthma"] = parse_bool(raw["has_asthma"], "has_asthma", False)
    if "has_purifier" in raw:
        out["has_purifier"] = parse_bool(raw["has_purifier"], "has_purifier", False)
    if "commute_mode" in raw:
        out["commute_mode"] = parse_enum(raw["commute_mode"], "commute_mode", COMMUTE_MODES, COMMUTE_MODES[0])
    if "cooking_fuel" in raw:
        out["cooking_fuel"] = parse_enum(raw["cooking_fuel"], "cooking_fuel", COOKING_FUELS, COOKING_FUELS[0])
    if "home_type" in raw:
        out["home_type"] = parse_enum(raw["home_type"], "home_type", HOME_TYPES, HOME_TYPES[0])
    if "budget_tier" in raw:
        out["budget_tier"] = parse_enum(raw["budget_tier"], "budget_tier", BUDGET_TIERS, BUDGET_TIERS[0])
    return out


def validate_choices(raw: Any) -> WhatIfChoices:
    """Validate what-if simulator choices, filling every missing field with its baseline value."""
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise ApiError(422, "invalid_field", "'choices' must be an object.")
    hours = parse_float(raw.get("outdoor_hours"), "outdoor_hours", 0, 24)
    return {
        "cooking_fuel": parse_enum(raw.get("cooking_fuel"), "cooking_fuel", COOKING_FUELS, "gas"),
        "purifier_mode": parse_enum(raw.get("purifier_mode"), "purifier_mode", PURIFIER_MODES, "none"),
        "window_habit": parse_enum(raw.get("window_habit"), "window_habit", WINDOW_HABITS, "always_open"),
        "mask_type": parse_enum(raw.get("mask_type"), "mask_type", MASK_TYPES, "none"),
        "commute_mode": parse_enum(raw.get("commute_mode"), "commute_mode", COMMUTE_MODES, "car"),
        "home_type": parse_enum(raw.get("home_type"), "home_type", HOME_TYPES, "apartment"),
        "outdoor_hours": 2.0 if hours is None else hours,
    }


def validate_language(value: Any) -> Language:
    """Response language allow-list: 'en' (default) or 'hi'."""
    return cast(Language, parse_enum(value, "language", LANGUAGES, "en"))


def validate_chat(body: Mapping[str, Any]) -> tuple[str, list[ChatTurn]]:
    """Validate the chat message and keep only the last well-formed, length-bounded history turns."""
    message = clean_text(body.get("message"), "message", MAX_MESSAGE_CHARS, required=True)
    raw_history = body.get("history") or []
    if not isinstance(raw_history, list):
        raise ApiError(422, "invalid_field", "'history' must be a list.")
    history: list[ChatTurn] = []
    for turn in raw_history[-MAX_HISTORY_TURNS:]:
        if not isinstance(turn, Mapping) or turn.get("role") not in CHAT_ROLES:
            continue
        content = _CONTROL_CHARS.sub("", str(turn.get("content", "")))[:MAX_HISTORY_CHARS].strip()
        if content:
            history.append({"role": cast(ChatRole, str(turn["role"])), "content": content})
    return message, history


def parse_city_list(raw: str | None) -> list[str]:
    """
    Parse a comma-separated list of city names for comparison.

    Each name is cleaned (control characters stripped, at most 100 chars); blanks and
    case-insensitive duplicates are dropped. Returns an empty list when nothing was given so the
    caller can apply its default. More than MAX_COMPARE_CITIES names raises 422.
    """
    names: list[str] = []
    seen: set[str] = set()
    for part in (raw or "").split(","):
        name = clean_text(part, "cities", MAX_CITY_CHARS)
        if name and name.lower() not in seen:
            seen.add(name.lower())
            names.append(name)
    if len(names) > MAX_COMPARE_CITIES:
        raise ApiError(422, "too_many_cities", f"'cities' accepts at most {MAX_COMPARE_CITIES} names.")
    return names


def validate_report(body: Mapping[str, Any]) -> ReportInput:
    """
    Validate a new community report submission and apply content moderation.

    Moderation (see backend.services.moderation) rejects links, contact details and obvious spam
    with ApiError(422). The duplicate-flood check needs stored reports, so the route applies it.
    """
    report: ReportInput = {
        "city": clean_text(body.get("city"), "city", 100, default="New Delhi"),
        "neighborhood": clean_text(body.get("neighborhood"), "neighborhood", 80, default="Central Block"),
        "report_type": parse_enum(body.get("report_type"), "report_type", REPORT_TYPES, REPORT_TYPES[1]),
        "severity": parse_enum(body.get("severity"), "severity", SEVERITIES, "Medium"),
        "description": clean_text(body.get("description"), "description", 400, required=True),
        "author": clean_text(body.get("author"), "author", 40, default="Community Member"),
    }
    moderate_report(report)
    return report


def parse_report_id(value: Any) -> int:
    """Required community report id: an integer in [1, MAX_REPORT_ID]."""
    report_id = parse_float(value, "report_id", 1, MAX_REPORT_ID)
    if report_id is None:
        raise ApiError(422, "missing_field", "'report_id' is required.")
    return int(report_id)


MAX_PLAN_ACTIVITIES = 8


def _parse_plan_window(value: Any, field: str) -> tuple[int, int] | None:
    """Optional preferred clock window ``[start_hour, end_hour]`` (whole hours 0–24; end < start wraps midnight)."""
    if value is None:
        return None
    if not isinstance(value, list) or len(value) != 2:
        raise ApiError(422, "invalid_window", f"'{field}' must be a list of two hours [start, end].")
    hours: list[int] = []
    for part in value:
        if isinstance(part, bool):
            raise ApiError(422, "invalid_window", f"'{field}' hours must be numbers.")
        hour = parse_float(part, field, 0, 24)
        if hour is None or not hour.is_integer():
            raise ApiError(422, "invalid_window", f"'{field}' hours must be whole numbers between 0 and 24.")
        hours.append(int(hour))
    start, end = hours
    if start % 24 == end % 24 and not (start == 0 and end == 24):
        raise ApiError(422, "invalid_window", f"'{field}' must not start and end at the same hour.")
    return start, end


def validate_plan_activities(raw: Any) -> list[PlanActivityRequest]:
    """
    Validate the day-planner activity list.

    Each item is ``{"id": <allow-listed id>, "enabled"?: bool, "window"?: [start, end]}``. Disabled
    items are dropped; ids must be unique; at most MAX_PLAN_ACTIVITIES items. A missing list means
    "plan every activity with its default window".
    """
    if raw is None:
        return [{"id": activity_id, "window": None} for activity_id in ACTIVITY_IDS]
    if not isinstance(raw, list):
        raise ApiError(422, "invalid_field", "'activities' must be a list.")
    if len(raw) > MAX_PLAN_ACTIVITIES:
        raise ApiError(422, "too_many_activities", f"'activities' accepts at most {MAX_PLAN_ACTIVITIES} items.")
    out: list[PlanActivityRequest] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, Mapping):
            raise ApiError(422, "invalid_field", "Each activity must be an object.")
        if item.get("id") in (None, ""):
            raise ApiError(422, "missing_field", "'activities[].id' is required.")
        activity_id = parse_enum(item.get("id"), "activities[].id", ACTIVITY_IDS, "")
        if activity_id in seen:
            raise ApiError(422, "duplicate_activity", f"Activity '{activity_id}' is listed more than once.")
        seen.add(activity_id)
        window = _parse_plan_window(item.get("window"), f"{activity_id}.window")
        if parse_bool(item.get("enabled"), "activities[].enabled", True):
            out.append({"id": activity_id, "window": window})
    return out


def validate_tracker_action(body: Mapping[str, Any]) -> TrackerAction:
    """Validate a habit-tracker action toggle."""
    return {
        "action_id": clean_text(body.get("action_id"), "action_id", 64, required=True),
        "title": clean_text(body.get("title"), "title", 160, default="Clean-Air Action"),
        "category": clean_text(body.get("category"), "category", 60, default="Daily Routine"),
        "city": clean_text(body.get("city"), "city", 100, default="Unknown"),
        "pm25_saved_ugm3": parse_float(body.get("pm25_saved_ugm3"), "pm25_saved_ugm3", 0, 1000) or 0.0,
        "co2_saved_kg": parse_float(body.get("co2_saved_kg"), "co2_saved_kg", 0, 1000) or 0.0,
    }


def parse_client_id(value: str | None) -> str:
    """Anonymous per-browser identifier (UUID). Scopes profile & tracker data per user."""
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError):
        raise ApiError(400, "invalid_client_id", "Missing or invalid X-Client-Id header (expected a UUID).") from None


async def read_json(request: Request, max_bytes: int) -> dict[str, Any]:
    """Read a JSON object body, enforcing a byte limit before and after reading."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > max_bytes:
        raise ApiError(413, "payload_too_large", f"Request body must be under {max_bytes} bytes.")
    body = await request.body()
    if len(body) > max_bytes:
        raise ApiError(413, "payload_too_large", f"Request body must be under {max_bytes} bytes.")
    if not body:
        return {}
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ApiError(400, "invalid_json", "Request body must be valid JSON.") from None
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json", "Request body must be a JSON object.")
    return data
