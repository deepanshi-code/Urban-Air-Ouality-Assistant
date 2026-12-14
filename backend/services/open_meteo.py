"""
Open-Meteo HTTP client and response parsing (free, zero-key Air Quality, Weather & Geocoding APIs).

Network functions never raise for upstream problems: they log and return None / [] so callers can
fall back to calibrated presets. The pooled client is created lazily and closed on shutdown.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, TypedDict

import httpx

from backend.ai.ml_model import pm25_to_us_aqi
from backend.models import CitySummary

__all__ = [
    "AIR_QUALITY_URL",
    "GEOCODING_URL",
    "WEATHER_URL",
    "LiveReadings",
    "Readings",
    "align_hourly_to_now",
    "close_http_client",
    "fetch_live_readings",
    "geocode",
    "get_http_client",
    "parse_geocoder_results",
    "parse_live_readings",
]

logger = logging.getLogger("uaqa.open_meteo")

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

_http_client: httpx.AsyncClient | None = None


class Readings(TypedDict):
    """Raw current readings (live or calibrated fallback) before enrichment."""

    pm25: float
    pm10: float
    no2: float
    o3: float
    so2: float
    co: float
    us_aqi: int
    temp_c: float
    humidity: float
    wind_kmh: float
    hourly_pm25: list[float] | None


class LiveReadings(Readings):
    """Live readings additionally carry the location's UTC offset."""

    utc_offset_seconds: int


def get_http_client() -> httpx.AsyncClient:
    """Shared pooled HTTP client (connection reuse across requests)."""
    global _http_client
    if _http_client is None or _http_client.is_closed:
        _http_client = httpx.AsyncClient(
            timeout=httpx.Timeout(4.5, connect=3.0),
            limits=httpx.Limits(max_connections=20, max_keepalive_connections=10),
            headers={"User-Agent": "UrbanAirQualityAssistant/2.0"},
        )
    return _http_client


async def close_http_client() -> None:
    """Close the pooled HTTP client (called on application shutdown)."""
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None


def parse_geocoder_results(payload: Any, query: str) -> list[CitySummary]:
    """Map Open-Meteo geocoder results to city summaries (the query is the fallback name)."""
    return [
        {
            "name": item.get("name", query),
            "country": item.get("country", ""),
            "region": item.get("admin1", ""),
            "lat": round(float(item["latitude"]), 4),
            "lon": round(float(item["longitude"]), 4),
            "preset": False,
        }
        for item in payload.get("results", [])
    ]


async def geocode(client: httpx.AsyncClient, query: str) -> list[CitySummary]:
    """Look up cities matching ``query``; [] on any upstream or parsing failure."""
    try:
        resp = await client.get(
            GEOCODING_URL,
            params={"name": query, "count": 6, "language": "en", "format": "json"},
        )
        resp.raise_for_status()
        return parse_geocoder_results(resp.json(), query)
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        logger.warning("Geocoding lookup failed for %r: %s", query, exc)
        return []


def align_hourly_to_now(times: list[str], values: list[Any], current_time: str | None) -> list[float] | None:
    """Return the next 24 hourly values starting at the current local hour (not at midnight)."""
    if not times or not values:
        return None
    start = 0
    if current_time:
        hour_prefix = current_time[:13]  # "YYYY-MM-DDTHH"
        start = next((i for i, t in enumerate(times) if t.startswith(hour_prefix)), 0)
    window = [float(v) for v in values[start : start + 24] if v is not None]
    return window or None


def parse_live_readings(aq_json: Any, wx_json: Any) -> LiveReadings | None:
    """Parse Open-Meteo air-quality and weather payloads; None when PM2.5 is missing."""
    cur_aq = aq_json.get("current", {})
    cur_wx = wx_json.get("current", {})
    if cur_aq.get("pm2_5") is None:
        return None
    pm25 = round(float(cur_aq["pm2_5"]), 1)
    hourly = aq_json.get("hourly", {})
    return {
        "pm25": pm25,
        "pm10": round(float(cur_aq.get("pm10") or pm25 * 1.5), 1),
        "no2": round(float(cur_aq.get("nitrogen_dioxide") or 0.0), 1),
        "o3": round(float(cur_aq.get("ozone") or 0.0), 1),
        "so2": round(float(cur_aq.get("sulphur_dioxide") or 0.0), 1),
        "co": round(float(cur_aq.get("carbon_monoxide") or 0.0), 1),
        "us_aqi": int(cur_aq.get("us_aqi") or pm25_to_us_aqi(pm25)),
        "temp_c": round(float(cur_wx.get("temperature_2m") or 12.0), 1),
        "humidity": round(float(cur_wx.get("relative_humidity_2m") or 65.0), 0),
        "wind_kmh": round(float(cur_wx.get("wind_speed_10m") or 8.0), 1),
        "utc_offset_seconds": int(aq_json.get("utc_offset_seconds", 0)),
        "hourly_pm25": align_hourly_to_now(hourly.get("time", []), hourly.get("pm2_5", []), cur_aq.get("time")),
    }


async def fetch_live_readings(client: httpx.AsyncClient, lat: float, lon: float) -> LiveReadings | None:
    """Fetch current air-quality + weather from Open-Meteo concurrently. None on any failure."""
    try:
        aq_resp, wx_resp = await asyncio.gather(
            client.get(
                AIR_QUALITY_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "us_aqi,pm10,pm2_5,carbon_monoxide,nitrogen_dioxide,sulphur_dioxide,ozone",
                    "hourly": "pm2_5",
                    "forecast_days": 2,
                    "timezone": "auto",
                },
            ),
            client.get(
                WEATHER_URL,
                params={
                    "latitude": lat,
                    "longitude": lon,
                    "current": "temperature_2m,relative_humidity_2m,wind_speed_10m",
                    "timezone": "auto",
                },
            ),
        )
        aq_resp.raise_for_status()
        wx_resp.raise_for_status()
        return parse_live_readings(aq_resp.json(), wx_resp.json())
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo fetch failed for (%s, %s): %s", lat, lon, exc)
        return None
