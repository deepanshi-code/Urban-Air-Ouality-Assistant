"""
Curated city presets: static calibration data loaded once from `backend/data/cities.json`.

Each preset carries coordinates, the local UTC offset, a winter-smog note and calibrated fallback
readings used when live telemetry is unavailable. The file is validated on load so a malformed
edit fails fast at startup instead of surfacing as a KeyError mid-request.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from backend.models import CityPreset

CITIES_PATH = Path(__file__).resolve().parent.parent / "data" / "cities.json"

_TEXT_FIELDS = ("name", "country", "region", "winter_note")
_NUMBER_FIELDS = (
    "utc_offset_hours",
    "lat",
    "lon",
    "fallback_pm25",
    "fallback_pm10",
    "fallback_no2",
    "fallback_o3",
    "fallback_so2",
    "fallback_co",
    "fallback_temp_c",
    "fallback_humidity",
    "fallback_wind_kmh",
)
REQUIRED_KEYS = frozenset(_TEXT_FIELDS + _NUMBER_FIELDS)


class CityDataError(ValueError):
    """Raised when the curated city file is missing fields or has wrongly typed values."""


def _validate_entry(index: int, entry: Any) -> CityPreset:
    if not isinstance(entry, dict):
        raise CityDataError(f"City #{index} must be a JSON object.")
    missing = REQUIRED_KEYS - entry.keys()
    if missing:
        raise CityDataError(f"City #{index} is missing keys: {', '.join(sorted(missing))}.")
    for key in _TEXT_FIELDS:
        if not isinstance(entry[key], str) or not entry[key].strip():
            raise CityDataError(f"City #{index} field '{key}' must be a non-empty string.")
    for key in _NUMBER_FIELDS:
        value = entry[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise CityDataError(f"City #{index} field '{key}' must be a number.")
    if not (-90 <= entry["lat"] <= 90 and -180 <= entry["lon"] <= 180):
        raise CityDataError(f"City #{index} has out-of-range coordinates.")
    return cast(CityPreset, {key: entry[key] for key in sorted(REQUIRED_KEYS)})


def load_cities(path: Path = CITIES_PATH) -> tuple[CityPreset, ...]:
    """Read and validate the curated presets. The first entry is the app-wide default city."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CityDataError(f"Cannot read curated cities from {path}: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise CityDataError("Curated cities file must contain a non-empty JSON list.")
    cities = tuple(_validate_entry(i, entry) for i, entry in enumerate(raw))
    names = [c["name"].lower() for c in cities]
    if len(set(names)) != len(names):
        raise CityDataError("Curated city names must be unique.")
    return cities


CURATED_CITIES: tuple[CityPreset, ...] = load_cities()


def preset_names() -> list[str]:
    """Names of all curated presets, in file order."""
    return [c["name"] for c in CURATED_CITIES]
