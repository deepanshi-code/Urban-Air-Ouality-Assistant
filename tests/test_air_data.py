"""Tests for the telemetry service: live parsing (mocked HTTP), fallback, caching, time alignment."""

from __future__ import annotations

import dataclasses

import httpx
import pytest

from backend.config import get_settings
from backend.services import air_data, open_meteo
from backend.services.cache import TTLCache


def _mock_transport(status: int = 200) -> httpx.MockTransport:
    times = [f"2026-11-28T{h:02d}:00" for h in range(24)] + [f"2026-11-29T{h:02d}:00" for h in range(24)]

    def handler(request: httpx.Request) -> httpx.Response:
        if status != 200:
            return httpx.Response(status)
        host = request.url.host
        if host.startswith("air-quality"):
            return httpx.Response(
                200,
                json={
                    "utc_offset_seconds": 19800,
                    "current": {
                        "time": "2026-11-28T10:00",
                        "pm2_5": 88.0,
                        "pm10": 140.0,
                        "us_aqi": 168,
                        "nitrogen_dioxide": 40.0,
                        "ozone": 20.0,
                        "sulphur_dioxide": 8.0,
                        "carbon_monoxide": 900.0,
                    },
                    "hourly": {"time": times, "pm2_5": list(range(48))},
                },
            )
        if host.startswith("api.open-meteo"):
            return httpx.Response(
                200, json={"current": {"temperature_2m": 11.0, "relative_humidity_2m": 70, "wind_speed_10m": 4.0}}
            )
        if host.startswith("geocoding"):
            return httpx.Response(
                200,
                json={
                    "results": [{"name": "Kanpur", "country": "India", "admin1": "UP", "latitude": 26.4499, "longitude": 80.3319}]
                },
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.fixture
def online(monkeypatch):
    """Turn offline mode off and route all HTTP through a mock transport."""

    def _enable(status: int = 200) -> None:
        monkeypatch.setattr(air_data, "get_settings", lambda: dataclasses.replace(get_settings(), offline_mode=False))
        mock_client = httpx.AsyncClient(transport=_mock_transport(status))
        monkeypatch.setattr(air_data, "get_http_client", lambda: mock_client)

    return _enable


async def test_offline_fallback_uses_calibrated_preset() -> None:
    data = await air_data.fetch_air_quality(city="New Delhi")
    assert data["data_source"] == "calibrated-winter-model"
    assert data["location"]["name"] == "New Delhi"
    assert len(data["pollutants"]) == 6
    assert len(data["ml_forecast"]["trajectory"]) == 24
    assert data["current"]["category"] == "Very Unhealthy"


async def test_results_are_cached() -> None:
    first = await air_data.fetch_air_quality(city="London")
    second = await air_data.fetch_air_quality(city="London")
    assert first is second


async def test_live_readings_are_parsed_and_aligned(online) -> None:
    online()
    data = await air_data.fetch_air_quality(city="Kanpur")
    assert data["data_source"] == "open-meteo-live"
    assert data["location"]["name"] == "Kanpur"
    assert data["current"]["us_aqi"] == 168
    assert data["current"]["pm25"] == 88.0
    assert data["weather"]["wind_speed_kmh"] == 4.0


async def test_upstream_failure_falls_back(online) -> None:
    online(status=503)
    data = await air_data.fetch_air_quality(city="Lahore")
    assert data["data_source"] == "calibrated-winter-model"


async def test_search_uses_geocoder_then_curated_fallback(online) -> None:
    assert len(await air_data.search_cities("")) == len(air_data.CURATED_CITIES)
    online()
    results = await air_data.search_cities("Kanpur")
    assert results[0]["name"] == "Kanpur" and results[0]["preset"] is False


async def test_search_offline_returns_curated_matches() -> None:
    results = await air_data.search_cities("india")
    assert [r["name"] for r in results] == ["New Delhi"]


def test_hourly_alignment_starts_at_current_hour() -> None:
    times = [f"2026-11-28T{h:02d}:00" for h in range(24)] + [f"2026-11-29T{h:02d}:00" for h in range(24)]
    values = list(range(48))
    aligned = open_meteo.align_hourly_to_now(times, values, "2026-11-28T15:00")
    assert aligned is not None and aligned[0] == 15 and len(aligned) == 24
    assert open_meteo.align_hourly_to_now([], [], None) is None


def test_find_curated_city_by_name_and_coordinates() -> None:
    assert air_data._find_curated_city("seoul")["name"] == "Seoul"
    assert air_data._find_curated_city(None, 51.0, 0.0)["name"] == "London"
    assert air_data._find_curated_city("xy")["name"] == "New Delhi"  # too short to fuzzy-match


@pytest.mark.parametrize(
    ("aqi", "category"),
    [
        (10, "Good"),
        (90, "Moderate"),
        (140, "Unhealthy for Sensitive Groups"),
        (190, "Unhealthy"),
        (250, "Very Unhealthy"),
        (420, "Hazardous"),
    ],
)
def test_aqi_categories(aqi: int, category: str) -> None:
    assert air_data.get_aqi_metadata(aqi)["category"] == category


def test_ttl_cache_expiry_and_lru_bound() -> None:
    cache: TTLCache[int] = TTLCache(ttl_seconds=10, max_entries=2)
    cache.set("a", 1, now=0)
    cache.set("b", 2, now=0)
    assert cache.get("a", now=5) == 1
    cache.set("c", 3, now=5)  # evicts least-recently-used "b"
    assert cache.get("b", now=5) is None
    assert cache.get("a", now=11) is None  # expired
    assert len(cache) == 1
