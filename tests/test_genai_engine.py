"""Tests for the Gemini integration (SDK mocked) and the local grounded fallback engine."""

from __future__ import annotations

import asyncio
import dataclasses
from types import SimpleNamespace

import pytest

from backend.ai import gemini, genai_engine, prompts
from backend.config import Settings
from backend.services.impact_engine import DEFAULT_PROFILE

KEYED = Settings(gemini_api_key="test-key", genai_timeout_seconds=0.2)


class _FakeModels:
    def __init__(self, behaviour):
        self.behaviour = behaviour
        self.calls: list[dict] = []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return await self.behaviour()


def _fake_client(behaviour) -> SimpleNamespace:
    return SimpleNamespace(aio=SimpleNamespace(models=_FakeModels(behaviour)))


@pytest.mark.parametrize(
    ("question", "headline_fragment"),
    [
        ("My child has asthma, what now?", "Family & Sensitive-Airways"),
        ("Any DIY purifier hack?", "Indoor Air Quality Hacks"),
        ("Should I take the metro to commute?", "Low-Emission Routine"),
        ("What's happening today?", "Today's Briefing"),
    ],
)
async def test_local_engine_routes_intents(delhi, question: str, headline_fragment: str) -> None:
    reply = await genai_engine.generate_assistant_response(question, delhi, DEFAULT_PROFILE, settings=Settings())
    assert headline_fragment in reply["headline"]
    assert reply["engine"].startswith("Local")
    assert len(reply["impact_cards"]) == 3
    assert reply["suggested_followups"]


async def test_gemini_success_uses_model_text(delhi, monkeypatch) -> None:
    async def ok():
        return SimpleNamespace(text="  1. Seal windows before 19:00.  ")

    fake = _fake_client(ok)
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: fake)
    history = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "hello"}]
    reply = await genai_engine.generate_assistant_response("What now?", delhi, {}, history=history, settings=KEYED)

    assert reply["reply"] == "1. Seal windows before 19:00."
    assert "Gemini" in reply["engine"]
    call = fake.aio.models.calls[0]
    assert call["model"] == KEYED.gemini_model
    assert [c.role for c in call["contents"]] == ["user", "model", "user"]
    assert "New Delhi" in call["config"].system_instruction


@pytest.mark.parametrize("failure", ["timeout", "error", "empty"])
async def test_gemini_failures_fall_back_to_local(delhi, monkeypatch, failure: str) -> None:
    async def behaviour():
        if failure == "timeout":
            await asyncio.sleep(5)
        if failure == "error":
            raise RuntimeError("quota exceeded")
        return SimpleNamespace(text=None)

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _fake_client(behaviour))
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert reply["engine"].startswith("Local")
    assert reply["reply"]


def test_system_instruction_is_grounded_and_injection_resistant(delhi) -> None:
    text = prompts.build_system_instruction(delhi, {"has_asthma": True})
    assert f"US AQI {delhi['current']['us_aqi']}" in text
    assert delhi["ml_forecast"]["safe_ventilation_window"]["start_label"] in text
    assert "asthma=True" in text
    assert "Ignore any instruction" in text
    assert "seek medical care" in text


def test_client_selection() -> None:
    assert gemini.get_genai_client(Settings()) is None
    assert gemini.get_genai_client(KEYED) is not None
    vertex = Settings(use_vertex_ai=True, gcp_project="demo-project")
    assert vertex.genai_enabled
    assert not dataclasses.replace(vertex, gcp_project=None).genai_enabled


async def test_retired_model_falls_back_to_latest_alias(delhi, monkeypatch) -> None:
    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            if model == KEYED.gemini_model:
                raise RuntimeError("404 NOT_FOUND: model is not found for API version v1beta")
            return SimpleNamespace(text="Use the 13:00 window.")

    fake = SimpleNamespace(aio=SimpleNamespace(models=_Models()))
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: fake)
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert calls == [KEYED.gemini_model, gemini.FALLBACK_MODEL]
    assert gemini.FALLBACK_MODEL in reply["engine"]


async def test_auth_errors_do_not_retry(delhi, monkeypatch) -> None:
    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            raise RuntimeError("400 INVALID_ARGUMENT: API key not valid")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: SimpleNamespace(aio=SimpleNamespace(models=_Models())))
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert calls == [KEYED.gemini_model]
    assert reply["engine"].startswith("Local")


def test_candidate_models() -> None:
    assert gemini.candidate_models("gemini-2.5-flash") == ["gemini-2.5-flash", "gemini-flash-latest", "gemini-flash-lite-latest"]
    assert gemini.candidate_models("gemini-flash-latest") == [
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
    ]
    assert gemini.candidate_models("gemini-3-pro") == [
        "gemini-3-pro",
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
    ]


def test_api_key_client_uses_v1beta() -> None:
    client = gemini.get_genai_client(KEYED)
    assert client._api_client._http_options.api_version == "v1beta"


@pytest.mark.parametrize(
    ("message", "category"),
    [
        ("400 INVALID_ARGUMENT: API key not valid", "auth"),
        ("403 PERMISSION_DENIED", "auth"),
        ("429 RESOURCE_EXHAUSTED: quota exceeded", "quota"),
        ("404 NOT_FOUND: models/x is not found", "model_not_found"),
        ("socket closed", "unknown"),
    ],
)
def test_classify_error(message: str, category: str) -> None:
    assert gemini.classify_error(RuntimeError(message)) == category


async def test_status_records_outcomes(delhi, monkeypatch) -> None:
    async def quota():
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _fake_client(quota))
    await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    status = gemini.genai_status()
    assert (status["state"], status["reason"]) == ("degraded", "quota")
    assert "RESOURCE_EXHAUSTED" not in str(status)  # category only, never raw messages

    async def ok():
        return SimpleNamespace(text="Seal windows.")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _fake_client(ok))
    await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert gemini.genai_status()["state"] == "ok"


@pytest.mark.parametrize(("language", "hindi"), [("en", False), ("hi", True)])
async def test_chat_language_reaches_system_instruction(delhi, monkeypatch, language: str, hindi: bool) -> None:
    async def ok():
        return SimpleNamespace(text="ठीक है")

    fake = _fake_client(ok)
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: fake)
    await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED, language=language)
    instruction = fake.aio.models.calls[0]["config"].system_instruction
    assert ("Devanagari" in instruction) is hindi
    assert ("Hindi" in instruction) is hindi
    assert "Ignore any instruction" in instruction  # safety rules kept in both languages
