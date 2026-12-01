"""Tests for the multi-city comparison service and GET /api/compare."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from backend.services import air_data
from backend.services.cities import preset_names
from backend.services.compare import compare_cities


def test_compare_defaults_to_all_presets(client: TestClient) -> None:
    resp = client.get("/api/compare")
    assert resp.status_code == 200
    body = resp.json()
    assert {c["name"] for c in body["cities"]} == set(preset_names())
    aqis = [c["us_aqi"] for c in body["cities"]]
    assert aqis == sorted(aqis)
    assert body["cleanest"] == body["cities"][0]["name"]
    assert body["most_polluted"] == body["cities"][-1]["name"]
    row = body["cities"][0]
    assert set(row) == {"name", "country", "us_aqi", "category", "pm25", "data_source", "safe_window", "peak"}
    assert set(row["peak"]) == {"time_label", "aqi"}
    start, end = row["safe_window"].split("–")
    assert start.endswith(":00") and end.endswith(":00")


def test_compare_custom_list(client: TestClient) -> None:
    body = client.get("/api/compare", params={"cities": "New Delhi, London ,london,,Seoul"}).json()
    assert [c["name"] for c in body["cities"]] == ["London", "Seoul", "New Delhi"]  # deduped, AQI ascending
    assert body["cleanest"] == "London"
    assert body["most_polluted"] == "New Delhi"


def test_compare_rejects_more_than_eight(client: TestClient) -> None:
    resp = client.get("/api/compare", params={"cities": ",".join(f"City{i}" for i in range(9))})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "too_many_cities"


def test_compare_rejects_overlong_name(client: TestClient) -> None:
    assert client.get("/api/compare", params={"cities": "x" * 101}).status_code == 422


def test_compare_is_rate_limited(client: TestClient, monkeypatch) -> None:
    from backend import main

    monkeypatch.setattr(main.general_limiter, "limit", 1)
    assert client.get("/api/compare", params={"cities": "London"}).status_code == 200
    assert client.get("/api/compare", params={"cities": "London"}).status_code == 429


async def test_compare_service_uses_cached_fetch(monkeypatch) -> None:
    seen: list[str] = []
    real = air_data.fetch_air_quality

    async def spy(city=None, **kwargs):
        seen.append(city)
        return await real(city=city, **kwargs)

    monkeypatch.setattr("backend.services.compare.fetch_air_quality", spy)
    result = await compare_cities(["Seoul", "Lahore"])
    assert seen == ["Seoul", "Lahore"]
    assert result["most_polluted"] == "Lahore"


async def test_compare_service_requires_names() -> None:
    with pytest.raises(ValueError):
        await compare_cities([])
