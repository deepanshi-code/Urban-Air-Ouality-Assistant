"""Tests for the daily briefing: local path, Gemini structured output, validation, fallback, cache."""

from __future__ import annotations

import copy
import json
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from backend.ai import briefing, gemini
from backend.ai.local_engine import local_briefing, risk_level_for_aqi
from backend.config import Settings

KEYED = Settings(gemini_api_key="test-key", genai_timeout_seconds=0.2)

VALID = {
    "headline": "Seal up before the evening peak",
    "summary": "Smog is severe today. The afternoon window is the only safe time to ventilate.",
    "risk_level": "low",  # deliberately wrong: the server derives risk from measured AQI
    "actions": [
        {"title": "Ventilate briefly", "when": "13:00–16:00", "why": "Inversion lifts.", "impact": "-20 µg/m³ indoors"},
        {"title": "Run the purifier", "when": "Before 19:00", "why": "Peak smog at night.", "impact": "-48% dose"},
        {"title": "Mask up outdoors", "when": "Whenever outside", "why": "N95 blocks PM2.5.", "impact": "92% filtered"},
    ],
}


class _Models:
    def __init__(self, text: str | None = None, exc: Exception | None = None) -> None:
        self.text = text
        self.exc = exc
        self.calls: list[dict] = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc is not None:
            raise self.exc
        return SimpleNamespace(text=self.text)


def _use(monkeypatch, models: _Models) -> _Models:
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: SimpleNamespace(aio=SimpleNamespace(models=models)))
    return models


@pytest.mark.parametrize(
    ("aqi", "level"),
    [
        (0, "low"),
        (100, "low"),
        (101, "moderate"),
        (150, "moderate"),
        (151, "high"),
        (200, "high"),
        (201, "severe"),
        (500, "severe"),
    ],
)
def test_risk_level_bands(aqi: int, level: str) -> None:
    assert risk_level_for_aqi(aqi) == level


async def test_local_briefing_shape(delhi) -> None:
    result = local_briefing(delhi, {})
    assert result["generated_by"] == "local"
    assert result["language"] == "en"
    assert result["risk_level"] == risk_level_for_aqi(delhi["current"]["us_aqi"])
    assert result["headline"].startswith("New Delhi")
    window = delhi["ml_forecast"]["safe_ventilation_window"]
    assert result["actions"][0]["when"] == f"{window['start_label']}–{window['end_label']}"
    assert 3 <= len(result["actions"]) <= 4
    for action in result["actions"]:
        assert set(action) == {"title", "when", "why", "impact"}
        assert all(isinstance(v, str) and v for v in action.values())
    titles = [a["title"] for a in result["actions"]]
    assert len(set(titles)) == len(titles)


async def test_local_briefing_action_count_follows_risk(delhi) -> None:
    severe = local_briefing(delhi, {})  # New Delhi preset is "Very Unhealthy" (EPA term for AQI 201-300)
    assert severe["risk_level"] == "severe" and len(severe["actions"]) == 4
    clean = copy.deepcopy(delhi)
    clean["current"]["us_aqi"] = 40
    low = local_briefing(clean, {})
    assert low["risk_level"] == "low" and len(low["actions"]) == 3


async def test_local_briefing_for_hindi_request_reports_english(delhi) -> None:
    assert local_briefing(delhi, {}, "hi")["language"] == "en"


async def test_gemini_briefing_uses_structured_output(delhi, monkeypatch) -> None:
    models = _use(monkeypatch, _Models(text=json.dumps(VALID)))
    result = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    assert result["generated_by"] == "gemini"
    assert "Gemini" in result["engine"]
    assert result["headline"] == VALID["headline"]
    assert result["actions"] == VALID["actions"]
    assert result["risk_level"] == "severe"  # derived from AQI, not the model's "low"
    config = models.calls[0]["config"]
    assert config.response_mime_type == "application/json"
    assert config.response_json_schema["properties"]["actions"]["maxItems"] == 4
    assert "New Delhi" in config.system_instruction
    assert "Hindi" not in config.system_instruction


async def test_hindi_briefing_instructs_model(delhi, monkeypatch) -> None:
    models = _use(monkeypatch, _Models(text=json.dumps(VALID)))
    result = await briefing.generate_briefing(delhi, {}, "hi", "city:new delhi", settings=KEYED)
    assert result["language"] == "hi"
    instruction = models.calls[0]["config"].system_instruction
    assert "Hindi" in instruction and "Devanagari" in instruction


def _mutated(**changes) -> str:
    return json.dumps({**VALID, **changes})


@pytest.mark.parametrize(
    "payload",
    [
        "not json at all",
        json.dumps(["a", "list"]),
        _mutated(risk_level="apocalyptic"),
        _mutated(headline=""),
        _mutated(headline=123),
        _mutated(summary="x" * 5000),
        _mutated(actions="none"),
        _mutated(actions=VALID["actions"][:2]),
        _mutated(actions=VALID["actions"] * 2),
        _mutated(actions=[*VALID["actions"][:2], {"title": "Missing fields"}]),
        _mutated(actions=[*VALID["actions"][:2], "not an object"]),
    ],
)
async def test_invalid_briefing_falls_back_to_local(delhi, monkeypatch, payload: str) -> None:
    _use(monkeypatch, _Models(text=payload))
    result = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    assert result["generated_by"] == "local"
    assert gemini.genai_status()["reason"] == "invalid_response"


async def test_briefing_exception_falls_back_to_local(delhi, monkeypatch) -> None:
    _use(monkeypatch, _Models(exc=RuntimeError("429 RESOURCE_EXHAUSTED")))
    result = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    assert result["generated_by"] == "local"


async def test_briefing_cache_avoids_second_model_call(delhi, monkeypatch) -> None:
    models = _use(monkeypatch, _Models(text=json.dumps(VALID)))
    first = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    second = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    assert first is second
    assert len(models.calls) == 1
    await briefing.generate_briefing(delhi, {"has_asthma": True}, "en", "city:new delhi", settings=KEYED)
    await briefing.generate_briefing(delhi, {}, "hi", "city:new delhi", settings=KEYED)
    assert len(models.calls) == 3  # profile and language are part of the key


def test_cache_key_hashes_profile() -> None:
    key = briefing.briefing_cache_key("city:x", {"household_name": "Private Name"}, "en")
    assert "Private" not in key
    assert key == briefing.briefing_cache_key("city:x", {"household_name": "Private Name"}, "en")
    assert key != briefing.briefing_cache_key("city:x", {"household_name": "Other"}, "en")


def test_briefing_endpoint_local(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post(
        "/api/briefing",
        json={"location": {"city": "New Delhi"}, "profile": {"has_asthma": True}, "language": "en"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"generated_by", "engine", "language", "headline", "summary", "risk_level", "actions"}
    assert body["generated_by"] == "local"
    assert body["risk_level"] in {"low", "moderate", "high", "severe"}
    assert 3 <= len(body["actions"]) <= 4


def test_briefing_endpoint_validation(client: TestClient, headers: dict[str, str]) -> None:
    assert client.post("/api/briefing", json={"location": {"city": "London"}}).status_code == 400
    bad_lang = client.post("/api/briefing", json={"language": "fr"}, headers=headers)
    assert bad_lang.status_code == 422
    assert bad_lang.json()["error"]["code"] == "invalid_choice"
    assert client.post("/api/briefing", json={"profile": {"home_type": "castle"}}, headers=headers).status_code == 422
    assert client.post("/api/briefing", json={}, headers=headers).status_code == 200  # all fields optional


async def test_fallback_briefing_expires_quickly_so_gemini_can_recover(delhi, monkeypatch) -> None:
    from backend.services.cache import TTLCache

    calls: list[int] = []
    gemini_result = {**briefing.local_briefing(delhi, {}, "en"), "generated_by": "gemini"}

    async def flaky_gemini(*_args, **_kwargs):
        calls.append(1)
        return None if len(calls) == 1 else gemini_result  # first call: Gemini briefly unavailable

    monkeypatch.setattr(briefing, "_gemini_briefing", flaky_gemini)
    monkeypatch.setattr(briefing, "_fallback_cache", TTLCache(ttl_seconds=0))  # expire immediately
    first = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    second = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    assert first["generated_by"] == "local"
    assert second["generated_by"] == "gemini"  # recovered instead of being pinned to the fallback
    third = await briefing.generate_briefing(delhi, {}, "en", "city:new delhi", settings=KEYED)
    assert third is second and len(calls) == 2  # Gemini briefings stay cached


def test_fallback_cache_is_shorter_than_gemini_cache() -> None:
    assert briefing.FALLBACK_TTL_SECONDS < briefing.BRIEFING_TTL_SECONDS
