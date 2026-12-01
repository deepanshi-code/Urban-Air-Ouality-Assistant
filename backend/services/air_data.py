"""
Live Air Quality, Meteorology, and City Geocoding Service.

Uses Open-Meteo's free, zero-key Air Quality & Weather APIs when online,
with an automatic calibrated fallback for offline or sandboxed execution.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, TypedDict

import httpx

from backend.ai.ml_model import ml_engine, pm25_to_us_aqi
from backend.config import get_settings
from backend.models import AirQualityData, AqiMetadata, CityPreset, CitySummary, Pollutant
from backend.services.cache import TTLCache
from backend.services.cities import CURATED_CITIES

__all__ = [
    "CURATED_CITIES",
    "clear_caches",
    "close_http_client",
    "fetch_air_quality",
    "get_aqi_metadata",
    "get_http_client",
    "search_cities",
]

logger = logging.getLogger("uaqa.air_data")

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

_http_client: httpx.AsyncClient | None = None
_air_cache: TTLCache[AirQualityData] = TTLCache(ttl_seconds=get_settings().cache_ttl_seconds)
_geo_cache: TTLCache[list[CitySummary]] = TTLCache(ttl_seconds=3600)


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


def get_aqi_metadata(aqi: int) -> AqiMetadata:
    """Return EPA severity category, UI accent token, and plain-language guidance."""
    if aqi <= 50:
        return {
            "category": "Good",
            "tone": "emerald",
            "hex": "#22C55E",
            "summary": "Clean air — ideal for open-window cross-ventilation and outdoor family activity.",
            "mask_advice": "No mask needed",
        }
    if aqi <= 100:
        return {
            "category": "Moderate",
            "tone": "amber",
            "hex": "#EAB308",
            "summary": "Acceptable overall; sensitive individuals (asthma, toddlers) should pace vigorous outdoor play.",
            "mask_advice": "Optional for sensitive groups near busy roads",
        }
    if aqi <= 150:
        return {
            "category": "Unhealthy for Sensitive Groups",
            "tone": "orange",
            "hex": "#F97316",
            "summary": "Children, elderly, and asthma/heart households should shorten outdoor exertion and filter indoor air.",
            "mask_advice": "KN95/N95 recommended for sensitive groups",
        }
    if aqi <= 200:
        return {
            "category": "Unhealthy",
            "tone": "rose",
            "hex": "#EF4444",
            "summary": "Everyone begins experiencing respiratory strain. Shift exercise indoors and keep windows sealed outside clean windows.",
            "mask_advice": "N95/KN95 strongly advised outdoors",
        }
    if aqi <= 300:
        return {
            "category": "Very Poor",
            "tone": "crimson",
            "hex": "#DC2626",
            "summary": "Severe urban smog episode. Avoid outdoor exertion, run HEPA/DIY filtration continuously, and eliminate indoor smoke sources.",
            "mask_advice": "Well-fitted N95/FFP2 mandatory outdoors",
        }
    return {
        "category": "Hazardous",
        "tone": "purple",
        "hex": "#9333EA",
        "summary": "Emergency smog conditions. Stay indoors with active filtration, seal door drafts, and postpone non-essential trips.",
        "mask_advice": "Certified N95/P100 essential if stepping outside",
    }


def _preset_summary(c: CityPreset) -> CitySummary:
    return {
        "name": c["name"],
        "country": c["country"],
        "region": c["region"],
        "lat": c["lat"],
        "lon": c["lon"],
        "preset": True,
    }


def _find_curated_city(city_name: str | None = None, lat: float | None = None, lon: float | None = None) -> CityPreset:
    """Match a curated preset by name/region, else the geographically nearest preset."""
    if city_name:
        q = city_name.strip().lower()
        for c in CURATED_CITIES:
            if q == c["name"].lower():
                return c
        for c in CURATED_CITIES:
            if len(q) >= 3 and (q in c["name"].lower() or q in c["region"].lower()):
                return c
    if lat is not None and lon is not None:
        return min(CURATED_CITIES, key=lambda c: (c["lat"] - lat) ** 2 + (c["lon"] - lon) ** 2)
    return CURATED_CITIES[0]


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


def clear_caches() -> None:
    """Drop all cached telemetry and geocoding results."""
    _air_cache.clear()
    _geo_cache.clear()


def _parse_geocoder_results(payload: Any, query: str) -> list[CitySummary]:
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


async def search_cities(query: str) -> list[CitySummary]:
    """Search global cities via Open-Meteo Geocoding, falling back to curated presets."""
    q = query.strip()
    if not q:
        return [_preset_summary(c) for c in CURATED_CITIES]

    ql = q.lower()
    curated_matches = [
        _preset_summary(c)
        for c in CURATED_CITIES
        if ql in c["name"].lower() or ql in c["country"].lower() or ql in c["region"].lower()
    ]

    cached = _geo_cache.get(ql)
    if cached is not None:
        return cached

    if not get_settings().offline_mode:
        try:
            resp = await get_http_client().get(
                GEOCODING_URL,
                params={"name": q, "count": 6, "language": "en", "format": "json"},
            )
            resp.raise_for_status()
            results = _parse_geocoder_results(resp.json(), q)
            if results:
                _geo_cache.set(ql, results)
                return results
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            logger.warning("Geocoding lookup failed for %r: %s", q, exc)

    return curated_matches


def _align_hourly_to_now(times: list[str], values: list[Any], current_time: str | None) -> list[float] | None:
    """Return the next 24 hourly values starting at the current local hour (not at midnight)."""
    if not times or not values:
        return None
    start = 0
    if current_time:
        hour_prefix = current_time[:13]  # "YYYY-MM-DDTHH"
        start = next((i for i, t in enumerate(times) if t.startswith(hour_prefix)), 0)
    window = [float(v) for v in values[start : start + 24] if v is not None]
    return window or None


def _parse_live_readings(aq_json: Any, wx_json: Any) -> LiveReadings | None:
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
        "hourly_pm25": _align_hourly_to_now(hourly.get("time", []), hourly.get("pm2_5", []), cur_aq.get("time")),
    }


async def _fetch_live_readings(lat: float, lon: float) -> LiveReadings | None:
    """Fetch current air-quality + weather from Open-Meteo concurrently. None on any failure."""
    client = get_http_client()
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
        return _parse_live_readings(aq_resp.json(), wx_resp.json())
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo fetch failed for (%s, %s): %s", lat, lon, exc)
        return None


def _local_now(utc_offset_seconds: float) -> datetime:
    """Wall-clock time at the monitored city, independent of the server timezone."""
    return (datetime.now(UTC) + timedelta(seconds=utc_offset_seconds)).replace(tzinfo=None)


def _fallback_readings(preset: CityPreset) -> Readings:
    return {
        "pm25": preset["fallback_pm25"],
        "pm10": preset["fallback_pm10"],
        "no2": preset["fallback_no2"],
        "o3": preset["fallback_o3"],
        "so2": preset["fallback_so2"],
        "co": preset["fallback_co"],
        "us_aqi": pm25_to_us_aqi(preset["fallback_pm25"]),
        "temp_c": preset["fallback_temp_c"],
        "humidity": preset["fallback_humidity"],
        "wind_kmh": preset["fallback_wind_kmh"],
        "hourly_pm25": None,
    }


def _pollutant(key: str, name: str, value: float, who_limit: float, role: str) -> Pollutant:
    return {
        "key": key,
        "name": name,
        "value": value,
        "unit": "µg/m³",
        "who_limit": who_limit,
        "role": role,
        "who_multiple": round(value / who_limit, 1),
    }


def _build_pollutants(r: Readings) -> list[Pollutant]:
    """Pollutant table compared against WHO 2021 air quality guideline levels."""
    return [
        _pollutant("pm25", "PM2.5", r["pm25"], 15.0, "Fine soot & smog particles penetrating deep into alveoli & bloodstream"),
        _pollutant("pm10", "PM10", r["pm10"], 45.0, "Coarse road dust, construction silica, and ash irritating airways"),
        _pollutant("no2", "NO₂", r["no2"], 25.0, "Traffic exhaust & gas-stove combustion gas triggering asthma"),
        _pollutant("o3", "O₃", r["o3"], 100.0, "Ground-level ozone formed by sunlight reacting with vehicle emissions"),
        _pollutant("so2", "SO₂", r["so2"], 40.0, "Industrial & coal/diesel sulfur emissions causing bronchospasm"),
        _pollutant("co", "CO", r["co"], 4000.0, "Incomplete combustion gas reducing oxygen delivery in blood"),
    ]


async def fetch_air_quality(
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    country: str | None = None,
) -> AirQualityData:
    """
    Return live (or calibrated fallback) telemetry plus the ML 24h forecast for a location.

    Results are cached per location for CACHE_TTL_SECONDS. Treat the returned dict as read-only.
    """
    cache_key = f"{(city or '').strip().lower()}|{lat}|{lon}"
    cached = _air_cache.get(cache_key)
    if cached is not None:
        return cached

    preset = _find_curated_city(city, lat, lon)
    target_name = city.strip() if city else preset["name"]
    is_preset = target_name.lower() == preset["name"].lower()
    target_country = country or (preset["country"] if is_preset else "")
    target_lat = lat if lat is not None else preset["lat"]
    target_lon = lon if lon is not None else preset["lon"]

    # Unknown city without coordinates: resolve it through geocoding first.
    if city and lat is None and lon is None and not is_preset:
        matches = await search_cities(city)
        if matches:
            target_name = matches[0]["name"]
            target_country = matches[0]["country"]
            target_lat = matches[0]["lat"]
            target_lon = matches[0]["lon"]

    live = None if get_settings().offline_mode else await _fetch_live_readings(target_lat, target_lon)
    readings: Readings
    if live:
        data_source = "open-meteo-live"
        readings = live
        utc_offset_seconds = float(live["utc_offset_seconds"])
    else:
        data_source = "calibrated-winter-model"
        readings = _fallback_readings(preset)
        near_preset = is_preset or (abs(target_lat - preset["lat"]) < 1.0 and abs(target_lon - preset["lon"]) < 1.0)
        utc_offset_seconds = preset["utc_offset_hours"] * 3600.0 if near_preset else round(target_lon / 15.0) * 3600.0

    local_now = _local_now(utc_offset_seconds)
    pm25 = readings["pm25"]
    us_aqi = readings["us_aqi"]

    ml_forecast = ml_engine.predict_24h_trajectory(
        current_pm25=pm25,
        temperature_c=readings["temp_c"],
        wind_speed_kmh=readings["wind_kmh"],
        humidity_pct=readings["humidity"],
        live_hourly_pm25=readings["hourly_pm25"],
        now=local_now,
    )
    pollutants = _build_pollutants(readings)
    dominant = max(pollutants, key=lambda p: p["who_multiple"])["name"]

    result: AirQualityData = {
        "location": {
            "name": target_name,
            "country": target_country or preset["country"],
            "lat": target_lat,
            "lon": target_lon,
            "winter_context": preset["winter_note"],
        },
        "updated_at": local_now.strftime("%Y-%m-%d %H:%M"),
        "data_source": data_source,
        "current": {
            "us_aqi": us_aqi,
            "pm25": pm25,
            "pm10": readings["pm10"],
            "no2": readings["no2"],
            "o3": readings["o3"],
            "so2": readings["so2"],
            "co": readings["co"],
            "dominant_pollutant": dominant,
            # Berkeley Earth rule of thumb: 22 µg/m³ PM2.5 breathed for 24h ≈ 1 cigarette/day.
            "cigarette_equivalent_per_day": round(pm25 / 22.0, 1),
            "who_pm25_multiple": round(pm25 / 15.0, 1),
            **get_aqi_metadata(us_aqi),
        },
        "weather": {
            "temperature_c": readings["temp_c"],
            "humidity_pct": readings["humidity"],
            "wind_speed_kmh": readings["wind_kmh"],
        },
        "pollutants": pollutants,
        "ml_forecast": ml_forecast,
    }
    _air_cache.set(cache_key, result)
    return result
