"""
Live Air Quality, Meteorology, and City Geocoding Service.

Uses Open-Meteo's free, zero-key Air Quality & Weather APIs when online,
with an automatic calibrated fallback for offline or sandboxed execution.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from backend.ai.ml_model import ml_engine, pm25_to_us_aqi
from backend.config import get_settings
from backend.services.cache import TTLCache

logger = logging.getLogger("uaqa.air_data")

AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WEATHER_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"

_http_client: httpx.AsyncClient | None = None
_air_cache: TTLCache[dict[str, Any]] = TTLCache(ttl_seconds=get_settings().cache_ttl_seconds)
_geo_cache: TTLCache[list[dict[str, Any]]] = TTLCache(ttl_seconds=3600)


CURATED_CITIES: list[dict[str, Any]] = [
    {
        "name": "New Delhi",
        "utc_offset_hours": 5.5,
        "country": "India",
        "region": "Delhi NCR",
        "lat": 28.6139,
        "lon": 77.2090,
        "fallback_pm25": 168.0,
        "fallback_pm10": 265.0,
        "fallback_no2": 64.0,
        "fallback_o3": 38.0,
        "fallback_so2": 18.0,
        "fallback_co": 1450.0,
        "fallback_temp_c": 12.5,
        "fallback_humidity": 76.0,
        "fallback_wind_kmh": 5.2,
        "winter_note": "Severe winter thermal inversion + regional crop residue & vehicular smog.",
    },
    {
        "name": "Lahore",
        "utc_offset_hours": 5,
        "country": "Pakistan",
        "region": "Punjab",
        "lat": 31.5204,
        "lon": 74.3587,
        "fallback_pm25": 192.0,
        "fallback_pm10": 298.0,
        "fallback_no2": 58.0,
        "fallback_o3": 34.0,
        "fallback_so2": 22.0,
        "fallback_co": 1620.0,
        "fallback_temp_c": 13.0,
        "fallback_humidity": 81.0,
        "fallback_wind_kmh": 4.1,
        "winter_note": "Dense Indo-Gangetic basin fog mixing with urban diesel & brick-kiln plumes.",
    },
    {
        "name": "Beijing",
        "utc_offset_hours": 8,
        "country": "China",
        "region": "North China Plain",
        "lat": 39.9042,
        "lon": 116.4074,
        "fallback_pm25": 74.0,
        "fallback_pm10": 118.0,
        "fallback_no2": 48.0,
        "fallback_o3": 44.0,
        "fallback_so2": 11.0,
        "fallback_co": 880.0,
        "fallback_temp_c": 3.5,
        "fallback_humidity": 58.0,
        "fallback_wind_kmh": 8.4,
        "winter_note": "Cold continental high-pressure inversions trapping winter heating particulates.",
    },
    {
        "name": "London",
        "utc_offset_hours": 0,
        "country": "United Kingdom",
        "region": "Greater London",
        "lat": 51.5074,
        "lon": -0.1278,
        "fallback_pm25": 24.5,
        "fallback_pm10": 38.0,
        "fallback_no2": 39.0,
        "fallback_o3": 49.0,
        "fallback_so2": 5.0,
        "fallback_co": 410.0,
        "fallback_temp_c": 6.8,
        "fallback_humidity": 82.0,
        "fallback_wind_kmh": 14.5,
        "winter_note": "Wood-burning stoves and damp winter traffic NO2 pockets along urban canyons.",
    },
    {
        "name": "Los Angeles",
        "utc_offset_hours": -8,
        "country": "United States",
        "region": "California Basin",
        "lat": 34.0522,
        "lon": -118.2437,
        "fallback_pm25": 38.0,
        "fallback_pm10": 62.0,
        "fallback_no2": 46.0,
        "fallback_o3": 78.0,
        "fallback_so2": 4.5,
        "fallback_co": 620.0,
        "fallback_temp_c": 16.5,
        "fallback_humidity": 52.0,
        "fallback_wind_kmh": 9.2,
        "winter_note": "Mountain-ringed basin inversion trapping freeway NO2 and photochemical haze.",
    },
    {
        "name": "Krakow",
        "utc_offset_hours": 1,
        "country": "Poland",
        "region": "Lesser Poland",
        "lat": 50.0647,
        "lon": 19.9450,
        "fallback_pm25": 68.0,
        "fallback_pm10": 95.0,
        "fallback_no2": 34.0,
        "fallback_o3": 32.0,
        "fallback_so2": 19.0,
        "fallback_co": 920.0,
        "fallback_temp_c": 1.2,
        "fallback_humidity": 79.0,
        "fallback_wind_kmh": 6.0,
        "winter_note": "Vistula river valley fog trapping suburban solid-fuel heating smoke.",
    },
    {
        "name": "Mexico City",
        "utc_offset_hours": -6,
        "country": "Mexico",
        "region": "CDMX Valley",
        "lat": 19.4326,
        "lon": -99.1332,
        "fallback_pm25": 49.0,
        "fallback_pm10": 84.0,
        "fallback_no2": 52.0,
        "fallback_o3": 92.0,
        "fallback_so2": 12.0,
        "fallback_co": 780.0,
        "fallback_temp_c": 15.0,
        "fallback_humidity": 48.0,
        "fallback_wind_kmh": 7.5,
        "winter_note": "High-altitude valley thermal inversion concentrating morning exhaust and midday ozone.",
    },
    {
        "name": "Seoul",
        "utc_offset_hours": 9,
        "country": "South Korea",
        "region": "Seoul Capital",
        "lat": 37.5665,
        "lon": 126.9780,
        "fallback_pm25": 42.0,
        "fallback_pm10": 72.0,
        "fallback_no2": 43.0,
        "fallback_o3": 46.0,
        "fallback_so2": 7.5,
        "fallback_co": 590.0,
        "fallback_temp_c": 4.0,
        "fallback_humidity": 61.0,
        "fallback_wind_kmh": 10.1,
        "winter_note": "Winter westerly fine-dust events combined with dense metropolitan traffic.",
    },
]


def get_aqi_metadata(aqi: int) -> dict[str, Any]:
    """Return EPA severity category, UI accent token, cigarette equivalent, and guidance."""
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


def _preset_summary(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": c["name"],
        "country": c["country"],
        "region": c["region"],
        "lat": c["lat"],
        "lon": c["lon"],
        "preset": True,
    }


def _find_curated_city(city_name: str | None = None, lat: float | None = None, lon: float | None = None) -> dict[str, Any]:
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
        return min(
            CURATED_CITIES,
            key=lambda c: (c["lat"] - lat) ** 2 + (c["lon"] - lon) ** 2,
        )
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
    global _http_client
    if _http_client is not None and not _http_client.is_closed:
        await _http_client.aclose()
    _http_client = None


def clear_caches() -> None:
    _air_cache.clear()
    _geo_cache.clear()


async def search_cities(query: str) -> list[dict[str, Any]]:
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
            results = [
                {
                    "name": item.get("name", q),
                    "country": item.get("country", ""),
                    "region": item.get("admin1", ""),
                    "lat": round(float(item["latitude"]), 4),
                    "lon": round(float(item["longitude"]), 4),
                    "preset": False,
                }
                for item in resp.json().get("results", [])
            ]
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


async def _fetch_live_readings(lat: float, lon: float) -> dict[str, Any] | None:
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
        aq_json = aq_resp.json()
        wx_json = wx_resp.json()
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
    except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
        logger.warning("Open-Meteo fetch failed for (%s, %s): %s", lat, lon, exc)
        return None


def _local_now(utc_offset_seconds: float) -> datetime:
    """Wall-clock time at the monitored city, independent of the server timezone."""
    return (datetime.now(UTC) + timedelta(seconds=utc_offset_seconds)).replace(tzinfo=None)


def _fallback_readings(preset: dict[str, Any]) -> dict[str, Any]:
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


def _build_pollutants(r: dict[str, Any]) -> list[dict[str, Any]]:
    """Pollutant table compared against WHO 2021 air quality guideline levels."""
    pollutants = [
        {
            "key": "pm25",
            "name": "PM2.5",
            "value": r["pm25"],
            "unit": "µg/m³",
            "who_limit": 15.0,
            "role": "Fine soot & smog particles penetrating deep into alveoli & bloodstream",
        },
        {
            "key": "pm10",
            "name": "PM10",
            "value": r["pm10"],
            "unit": "µg/m³",
            "who_limit": 45.0,
            "role": "Coarse road dust, construction silica, and ash irritating airways",
        },
        {
            "key": "no2",
            "name": "NO₂",
            "value": r["no2"],
            "unit": "µg/m³",
            "who_limit": 25.0,
            "role": "Traffic exhaust & gas-stove combustion gas triggering asthma",
        },
        {
            "key": "o3",
            "name": "O₃",
            "value": r["o3"],
            "unit": "µg/m³",
            "who_limit": 100.0,
            "role": "Ground-level ozone formed by sunlight reacting with vehicle emissions",
        },
        {
            "key": "so2",
            "name": "SO₂",
            "value": r["so2"],
            "unit": "µg/m³",
            "who_limit": 40.0,
            "role": "Industrial & coal/diesel sulfur emissions causing bronchospasm",
        },
        {
            "key": "co",
            "name": "CO",
            "value": r["co"],
            "unit": "µg/m³",
            "who_limit": 4000.0,
            "role": "Incomplete combustion gas reducing oxygen delivery in blood",
        },
    ]
    for p in pollutants:
        p["who_multiple"] = round(p["value"] / p["who_limit"], 1)
    return pollutants


async def fetch_air_quality(
    city: str | None = None,
    lat: float | None = None,
    lon: float | None = None,
    country: str | None = None,
) -> dict[str, Any]:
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

    result = {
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
