"""
Live Air Quality, Meteorology, and City Geocoding Service (orchestration and caching).

Uses Open-Meteo's free, zero-key APIs when online (see `open_meteo`), with an automatic calibrated
fallback for offline or sandboxed execution, and enriches readings with AQI metadata (see `aqi`)
and the ML 24 h forecast.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from backend.ai.ml_model import ml_engine, pm25_to_us_aqi
from backend.config import get_settings
from backend.models import AirQualityData, CityPreset, CitySummary
from backend.services.aqi import build_pollutants, get_aqi_metadata
from backend.services.cache import TTLCache
from backend.services.cities import CURATED_CITIES
from backend.services.open_meteo import (
    Readings,
    close_http_client,
    fetch_live_readings,
    geocode,
    get_http_client,
)

__all__ = [
    "CURATED_CITIES",
    "clear_caches",
    "close_http_client",
    "fetch_air_quality",
    "get_aqi_metadata",
    "get_http_client",
    "search_cities",
]


_air_cache: TTLCache[AirQualityData] = TTLCache(ttl_seconds=get_settings().cache_ttl_seconds)
_geo_cache: TTLCache[list[CitySummary]] = TTLCache(ttl_seconds=3600)


def _preset_summary(c: CityPreset) -> CitySummary:
    """Public summary of a curated preset (calibration data omitted)."""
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


def clear_caches() -> None:
    """Drop all cached telemetry and geocoding results."""
    _air_cache.clear()
    _geo_cache.clear()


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
        results = await geocode(get_http_client(), q)
        if results:
            _geo_cache.set(ql, results)
            return results

    return curated_matches


def _local_now(utc_offset_seconds: float) -> datetime:
    """Wall-clock time at the monitored city, independent of the server timezone."""
    return (datetime.now(UTC) + timedelta(seconds=utc_offset_seconds)).replace(tzinfo=None)


def _fallback_readings(preset: CityPreset) -> Readings:
    """Calibrated winter readings for a preset, used when live telemetry is unavailable."""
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

    live = None if get_settings().offline_mode else await fetch_live_readings(get_http_client(), target_lat, target_lon)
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
    pollutants = build_pollutants(readings)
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
