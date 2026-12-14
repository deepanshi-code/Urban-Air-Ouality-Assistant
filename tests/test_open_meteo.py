"""Tests for the Open-Meteo client module: pooled client lifecycle and failure-tolerant parsing."""

from __future__ import annotations

import httpx

from backend.services import open_meteo


async def test_http_client_is_pooled_and_closable() -> None:
    await open_meteo.close_http_client()
    first = open_meteo.get_http_client()
    assert open_meteo.get_http_client() is first
    await open_meteo.close_http_client()
    assert first.is_closed
    second = open_meteo.get_http_client()
    assert second is not first
    await open_meteo.close_http_client()


async def test_geocode_returns_empty_list_on_upstream_error() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(503)))
    assert await open_meteo.geocode(client, "Kanpur") == []
    bad_json = httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(200, content=b"not json")))
    assert await open_meteo.geocode(bad_json, "Kanpur") == []


def test_parse_geocoder_results_uses_query_as_fallback_name() -> None:
    results = open_meteo.parse_geocoder_results({"results": [{"latitude": 1.23456, "longitude": 2.0}]}, "Somewhere")
    assert results == [{"name": "Somewhere", "country": "", "region": "", "lat": 1.2346, "lon": 2.0, "preset": False}]
    assert open_meteo.parse_geocoder_results({}, "x") == []


def test_parse_live_readings_requires_pm25_and_fills_defaults() -> None:
    assert open_meteo.parse_live_readings({"current": {}}, {}) is None
    readings = open_meteo.parse_live_readings({"current": {"pm2_5": 40}}, {})
    assert readings is not None
    assert readings["pm10"] == 60.0 and readings["temp_c"] == 12.0 and readings["hourly_pm25"] is None
    assert readings["us_aqi"] > 0 and readings["utc_offset_seconds"] == 0


async def test_fetch_live_readings_returns_none_on_failure() -> None:
    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda _r: httpx.Response(500)))
    assert await open_meteo.fetch_live_readings(client, 28.6, 77.2) is None
