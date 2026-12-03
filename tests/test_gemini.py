"""Tests for Gemini diagnostics: error classification, status fields, and the fallback/retry chain."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from backend.ai import gemini, genai_engine
from backend.config import Settings

KEYED = Settings(gemini_api_key="test-key", genai_timeout_seconds=0.2)


class FakeAPIError(Exception):
    """Mimics google.genai.errors.APIError, which carries the HTTP status in `.code`."""

    def __init__(self, code: int, message: str) -> None:
        super().__init__(f"{code} {message}")
        self.code = code


def _client(models: object) -> SimpleNamespace:
    return SimpleNamespace(aio=SimpleNamespace(models=models))


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch) -> None:
    monkeypatch.setattr(gemini, "UNAVAILABLE_RETRY_DELAY_SECONDS", 0)


@pytest.mark.parametrize(
    ("exc", "category"),
    [
        (FakeAPIError(503, "UNAVAILABLE. The model is overloaded."), "unavailable"),
        (FakeAPIError(500, "INTERNAL"), "unavailable"),
        (RuntimeError("The model is overloaded, try later"), "unavailable"),
        (RuntimeError("503 Service Unavailable"), "unavailable"),
        (FakeAPIError(400, "INVALID_ARGUMENT: response_schema not supported"), "invalid_request"),
        (RuntimeError("400 INVALID_ARGUMENT: bad field"), "invalid_request"),
        (FakeAPIError(400, "INVALID_ARGUMENT: API key not valid"), "auth"),
        (FakeAPIError(404, "model gone"), "model_not_found"),
        (FakeAPIError(429, "slow down"), "quota"),
        (FakeAPIError(401, "nope"), "auth"),
        (RuntimeError("took 1500 ms"), "unknown"),  # numbers inside other words are not status codes
    ],
)
def test_classify_error_categories(exc: Exception, category: str) -> None:
    assert gemini.classify_error(exc) == category


def test_error_code_of() -> None:
    assert gemini.error_code_of(FakeAPIError(503, "x")) == 503
    assert gemini.error_code_of(RuntimeError("503")) is None
    assert gemini.error_code_of(SimpleNamespace(code=True)) is None  # type: ignore[arg-type]


async def test_status_exposes_code_and_type_but_not_message(delhi, monkeypatch) -> None:
    class _Models:
        async def generate_content(self, **_kwargs):
            raise FakeAPIError(400, "INVALID_ARGUMENT: secret-ish detail")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _client(_Models()))
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert reply["engine"].startswith("Local")
    status = gemini.genai_status()
    assert status["reason"] == "invalid_request"
    assert status["error_code"] == 400
    assert status["error_type"] == "FakeAPIError"
    assert "secret" not in str(status)


async def test_unavailable_retries_once_then_next_model(delhi, monkeypatch) -> None:
    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            if model == KEYED.gemini_model:
                raise FakeAPIError(503, "UNAVAILABLE")
            return SimpleNamespace(text="Seal windows.")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _client(_Models()))
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert calls == [KEYED.gemini_model, KEYED.gemini_model, gemini.FALLBACK_MODEL]
    assert gemini.FALLBACK_MODEL in reply["engine"]
    assert gemini.genai_status()["state"] == "ok"


async def test_unavailable_recovers_on_same_model_retry(delhi, monkeypatch) -> None:
    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            if len(calls) == 1:
                raise FakeAPIError(503, "UNAVAILABLE")
            return SimpleNamespace(text="Retry worked.")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _client(_Models()))
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert calls == [KEYED.gemini_model, KEYED.gemini_model]
    assert reply["reply"] == "Retry worked."


async def test_all_models_unavailable_falls_back_to_local(delhi, monkeypatch) -> None:
    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            raise FakeAPIError(503, "UNAVAILABLE")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _client(_Models()))
    reply = await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert len(calls) == 2 * len(gemini.candidate_models(KEYED.gemini_model))
    assert reply["engine"].startswith("Local")
    assert gemini.genai_status()["reason"] == "unavailable"


async def test_invalid_request_does_not_retry(delhi, monkeypatch) -> None:
    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            raise FakeAPIError(400, "INVALID_ARGUMENT: bad schema")

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _client(_Models()))
    await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    assert calls == [KEYED.gemini_model]


async def test_timeout_status_records_type(delhi, monkeypatch) -> None:
    import asyncio

    class _Models:
        async def generate_content(self, **_kwargs):
            await asyncio.sleep(5)

    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: _client(_Models()))
    await genai_engine.generate_assistant_response("Help", delhi, {}, settings=KEYED)
    status = gemini.genai_status()
    assert (status["reason"], status["error_type"], status["error_code"]) == ("timeout", "TimeoutError", None)


def test_vertex_client_creation() -> None:
    client = gemini.get_genai_client(Settings(use_vertex_ai=True, gcp_project="demo-project"))
    assert client is not None


def test_thinking_disabled_only_for_25_flash() -> None:
    from google.genai import types

    base = types.GenerateContentConfig(temperature=0.4)
    flash = gemini.config_for_model("gemini-2.5-flash", base)
    assert flash.thinking_config is not None and flash.thinking_config.thinking_budget == 0
    assert gemini.config_for_model("gemini-flash-latest", base).thinking_config is None
    assert base.thinking_config is None  # original config is not mutated


def test_breaker_skips_cooling_models_then_recovers() -> None:
    gemini.trip_breaker("gemini-flash-latest", now=100.0)
    assert gemini.available_models("gemini-flash-latest", now=101.0) == ["gemini-2.5-flash"]
    after = 100.0 + gemini.MODEL_COOLDOWN_SECONDS + 1
    assert gemini.available_models("gemini-flash-latest", now=after) == ["gemini-flash-latest", "gemini-2.5-flash"]


def test_breaker_never_leaves_no_candidates() -> None:
    for model in gemini.candidate_models("gemini-2.5-flash"):
        gemini.trip_breaker(model, now=0.0)
    assert gemini.available_models("gemini-2.5-flash", now=1.0) == gemini.candidate_models("gemini-2.5-flash")


async def test_timeout_moves_to_next_model_and_trips_breaker(monkeypatch) -> None:
    import asyncio
    from types import SimpleNamespace

    from google.genai import types

    calls: list[str] = []

    class _Models:
        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            if model == "gemini-flash-latest":
                await asyncio.sleep(5)
            return SimpleNamespace(text="Seal windows before the peak.")

    client = SimpleNamespace(aio=SimpleNamespace(models=_Models()))
    settings = Settings(gemini_api_key="k", gemini_model="gemini-flash-latest", genai_timeout_seconds=0.1)
    cfg = types.GenerateContentConfig()
    first = await gemini.generate_text(client, [], cfg, settings)
    assert first is not None and first.model == "gemini-2.5-flash"
    assert calls == ["gemini-flash-latest", "gemini-2.5-flash"]
    second = await gemini.generate_text(client, [], cfg, settings)
    assert second is not None and calls[-1] == "gemini-2.5-flash" and calls.count("gemini-flash-latest") == 1
