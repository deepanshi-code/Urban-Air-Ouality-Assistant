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
    # Tuned, without thinking, then minimal; after that give up: no other models are tried.
    assert calls == [KEYED.gemini_model] * 3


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
    latest = gemini.config_for_model("gemini-flash-latest", base)
    # Gemini 3.x Flash rejects MINIMAL live, so LOW is the first choice for non-2.5 models.
    assert latest.thinking_config is not None and latest.thinking_config.thinking_level == types.ThinkingLevel.LOW
    pro = gemini.config_for_model("gemini-3-pro", base)
    assert pro.thinking_config is not None and pro.thinking_config.thinking_level == types.ThinkingLevel.LOW
    assert base.thinking_config is None  # original config is not mutated


def test_breaker_skips_cooling_models_then_recovers() -> None:
    gemini.trip_breaker("gemini-flash-latest", now=100.0)
    assert gemini.available_models("gemini-flash-latest", now=101.0) == ["gemini-flash-lite-latest", "gemini-2.5-flash"]
    after = 100.0 + gemini.MODEL_COOLDOWN_SECONDS + 1
    assert gemini.available_models("gemini-flash-latest", now=after) == [
        "gemini-flash-latest",
        "gemini-flash-lite-latest",
        "gemini-2.5-flash",
    ]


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
    assert first is not None and first.model == "gemini-flash-lite-latest"
    assert calls == ["gemini-flash-latest", "gemini-flash-lite-latest"]
    second = await gemini.generate_text(client, [], cfg, settings)
    assert second is not None and calls[-1] == "gemini-flash-lite-latest" and calls.count("gemini-flash-latest") == 1


def test_rank_discovered_prefers_stable_full_flash_newest_first() -> None:
    names = [
        "gemini-2.5-flash",
        "gemini-3-flash",
        "gemini-3-flash-lite",
        "gemini-3.5-flash-preview",
        "gemini-3-flash-image",
        "gemini-3-pro",
        "text-embedding-004",
    ]
    assert gemini.rank_discovered(names) == [
        "gemini-3-flash",
        "gemini-2.5-flash",
        "gemini-3-flash-lite",
        "gemini-3.5-flash-preview",
    ]


class _ListedModel:
    def __init__(self, name: str, actions: list[str]) -> None:
        self.name = name
        self.supported_actions = actions


class _Pager:
    def __init__(self, models: list[_ListedModel]) -> None:
        self._models = models

    def __aiter__(self):
        async def gen():
            for m in self._models:
                yield m

        return gen()


def _discovery_client(models: list[_ListedModel], generate=None, fail: bool = False):
    calls: list[str] = []

    class _Models:
        async def list(self):
            calls.append("list")
            if fail:
                raise RuntimeError("network down")
            return _Pager(models)

        async def generate_content(self, *, model, contents, config):
            calls.append(model)
            return await generate(model, config)

    return SimpleNamespace(aio=SimpleNamespace(models=_Models())), calls


async def test_discovery_filters_ranks_and_caches() -> None:
    client, calls = _discovery_client(
        [
            _ListedModel("models/gemini-3-flash", ["generateContent", "countTokens"]),
            _ListedModel("models/gemini-3-flash-tts", ["generateContent"]),
            _ListedModel("models/text-embedding-004", ["embedContent"]),
        ]
    )
    assert await gemini.discover_models(client, now=0.0) == ["gemini-3-flash"]
    assert await gemini.discover_models(client, now=60.0) == ["gemini-3-flash"]
    assert calls.count("list") == 1  # cached
    assert gemini.discovered_models() == ["gemini-3-flash"]
    await gemini.discover_models(client, now=gemini.DISCOVERY_TTL_SECONDS + 1)
    assert calls.count("list") == 2  # refreshed after the TTL


async def test_discovery_failure_is_harmless_and_retried_soon() -> None:
    client, calls = _discovery_client([], fail=True)
    assert await gemini.discover_models(client, now=0.0) == []
    await gemini.discover_models(client, now=gemini.DISCOVERY_RETRY_SECONDS + 1)
    assert calls.count("list") == 2


async def test_generate_uses_discovered_model_when_configured_ones_are_gone() -> None:
    from google.genai import types

    async def generate(model, config):
        if model != "gemini-3-flash":
            raise RuntimeError("404 NOT_FOUND: model is not found")
        return SimpleNamespace(text="Ventilate 14:00-17:00.")

    client, calls = _discovery_client([_ListedModel("models/gemini-3-flash", ["generateContent"])], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-2.5-flash", genai_timeout_seconds=1)
    result = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert result is not None and result.model == "gemini-3-flash"
    assert calls[:3] == ["list", "gemini-2.5-flash", "gemini-3-flash"]


async def test_rejected_thinking_setting_is_retried_with_defaults() -> None:
    from google.genai import types

    seen: list[object] = []

    async def generate(model, config):
        seen.append(config.thinking_config)
        if config.thinking_config is not None:
            raise RuntimeError("400 INVALID_ARGUMENT: thinking_level is not supported for this model")
        return SimpleNamespace(text="Seal windows.")

    client, _ = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-3-flash", genai_timeout_seconds=1)
    result = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert result is not None and result.text == "Seal windows."
    # LOW level, then zero budget, are both rejected; the default-thinking request is accepted.
    assert seen[0] is not None and seen[1] is not None and seen[2] is None


def test_unsupported_setting_is_not_mistaken_for_missing_model() -> None:
    err = RuntimeError("400 INVALID_ARGUMENT: Thinking level is not supported for this model.")
    assert gemini.classify_error(err) == "invalid_request"
    gone = RuntimeError("404 NOT_FOUND. models/x is not found for API version v1beta, or is not supported for generateContent.")
    assert gemini.classify_error(gone) == "model_not_found"


async def test_quota_error_moves_to_next_model() -> None:
    from google.genai import types

    async def generate(model, config):
        if model == "gemini-flash-latest":
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded for model")
        return SimpleNamespace(text="Use the clean window.")

    client, _ = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-flash-latest", genai_timeout_seconds=1)
    result = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert result is not None and result.model == "gemini-flash-lite-latest"
    assert gemini.available_models("gemini-flash-latest")[0] == "gemini-flash-lite-latest"  # breaker tripped


async def test_discovery_note_reports_outcome_without_details() -> None:
    assert gemini.discovery_note() == "not_run"
    client, _ = _discovery_client([], fail=True)
    await gemini.discover_models(client, now=0.0)
    assert gemini.discovery_note() == "failed: RuntimeError"
    ok_client, _ = _discovery_client([_ListedModel("models/gemini-3-flash", ["generateContent"])])
    await gemini.discover_models(ok_client, now=gemini.DISCOVERY_RETRY_SECONDS + 1)
    assert gemini.discovery_note() == "ok (1 listed)"


def test_request_variants_simplify_progressively() -> None:
    from google.genai import types

    full = types.GenerateContentConfig(
        system_instruction="Ground in telemetry.",
        temperature=0.4,
        max_output_tokens=2048,
        safety_settings=gemini.SAFETY_SETTINGS,
        response_mime_type="application/json",
        response_json_schema={"type": "object"},
    )
    low, zero_budget, plain, minimal = gemini.request_variants("gemini-3-flash", full)
    assert low.thinking_config is not None and low.thinking_config.thinking_level == types.ThinkingLevel.LOW
    assert zero_budget.thinking_config is not None and zero_budget.thinking_config.thinking_budget == 0
    assert plain.thinking_config is None
    assert len(gemini.request_variants("gemini-2.5-flash", full)) == 3  # one light option for 2.5 models
    assert plain.safety_settings and plain.temperature == 0.4
    assert minimal.safety_settings is None and minimal.temperature is None and minimal.thinking_config is None
    # The grounding, token cap and output format always survive.
    assert minimal.system_instruction == "Ground in telemetry."
    assert minimal.max_output_tokens == 2048 and minimal.response_json_schema == {"type": "object"}


async def test_working_variant_is_remembered() -> None:
    from google.genai import types

    seen: list[object] = []

    async def generate(model, config):
        seen.append(config.safety_settings)
        if config.safety_settings:
            raise RuntimeError("400 INVALID_ARGUMENT: unsupported field")
        return SimpleNamespace(text="Seal windows.")

    client, _ = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-3-flash", genai_timeout_seconds=1)
    cfg = types.GenerateContentConfig(system_instruction="x", safety_settings=gemini.SAFETY_SETTINGS)
    assert await gemini.generate_text(client, [], cfg, settings) is not None
    first_round = len(seen)
    assert first_round == 4  # two light-thinking variants and the default one rejected, minimal accepted
    assert await gemini.generate_text(client, [], cfg, settings) is not None
    assert len(seen) == first_round + 1  # next request starts with the variant that worked


async def test_total_time_budget_caps_the_wait() -> None:
    import asyncio
    import time

    from google.genai import types

    async def generate(model, config):
        await asyncio.sleep(5)
        return SimpleNamespace(text="late")

    client, _ = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-3-flash", genai_timeout_seconds=1.0, genai_budget_seconds=2.5)
    started = time.monotonic()
    assert await gemini.generate_text(client, [], types.GenerateContentConfig(), settings) is None
    assert time.monotonic() - started < 3.5  # never more than the budget (plus scheduling slack)
    assert gemini.genai_status()["reason"] == "timeout"


async def test_attempt_trail_records_each_step_without_messages() -> None:
    from google.genai import types

    async def generate(model, config):
        if config.thinking_config is not None:
            raise RuntimeError("400 INVALID_ARGUMENT: secret detail about thinking")
        return SimpleNamespace(text="Seal windows.")

    client, _ = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-3-flash", genai_timeout_seconds=1)
    await gemini.generate_text(client, [], types.GenerateContentConfig(system_instruction="x"), settings)
    trail = gemini.recent_attempts()
    assert [(a["model"], a["variant"], a["outcome"]) for a in trail] == [
        ("gemini-3-flash", 0, "invalid_request"),
        ("gemini-3-flash", 1, "invalid_request"),
        ("gemini-3-flash", 2, "ok"),
    ]
    assert all(isinstance(a["seconds"], float) for a in trail)
    assert "secret" not in str(trail)


async def test_low_thinking_is_preferred_when_minimal_would_be_rejected() -> None:
    """Mirrors the live trail: a model that rejects MINIMAL but accepts LOW answers on the first try."""
    from google.genai import types

    async def generate(model, config):
        level = config.thinking_config.thinking_level if config.thinking_config else None
        if level == types.ThinkingLevel.MINIMAL:
            raise RuntimeError("400 INVALID_ARGUMENT: thinking level not supported")
        return SimpleNamespace(text="Seal windows.")

    client, calls = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-3.8-flash", genai_timeout_seconds=1)
    result = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert result is not None and calls.count("gemini-3.8-flash") == 1


async def test_last_working_model_is_tried_first() -> None:
    """Mirrors the live trail: big models overloaded, Lite answers; the next request goes straight to Lite."""
    from google.genai import types

    async def generate(model, config):
        if model != "gemini-flash-lite-latest":
            raise RuntimeError("503 UNAVAILABLE: model overloaded")
        return SimpleNamespace(text="Ventilate 13:00-16:00.")

    client, calls = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-flash-latest", genai_timeout_seconds=1)
    first = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert first is not None and first.model == "gemini-flash-lite-latest"
    before = len(calls)
    second = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert second is not None and calls[before:] == ["gemini-flash-lite-latest"]
    assert gemini.available_models("gemini-flash-latest")[0] == "gemini-flash-lite-latest"


# ---- startup warm-up ------------------------------------------------------------------------


async def test_warm_up_picks_the_fastest_working_model(monkeypatch) -> None:
    import asyncio

    delays = {"gemini-flash-latest": None, "gemini-flash-lite-latest": 0.05, "gemini-2.5-flash": 0.2}

    async def generate(model, config):
        delay = delays.get(model)
        if delay is None:
            raise RuntimeError("503 UNAVAILABLE: overloaded")
        await asyncio.sleep(delay)
        return SimpleNamespace(text="OK")

    client, _ = _discovery_client([], generate)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-flash-latest")
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: client)
    chosen = await gemini.warm_up(settings)
    assert chosen == "gemini-flash-lite-latest"
    assert gemini.available_models("gemini-flash-latest")[0] == "gemini-flash-lite-latest"
    outcomes = {(a["model"], a["outcome"]) for a in gemini.recent_attempts()}
    assert ("gemini-flash-latest", "warmup_unavailable") in outcomes
    assert ("gemini-flash-lite-latest", "warmup_ok") in outcomes


async def test_warm_up_walks_simpler_variants_on_400(monkeypatch) -> None:
    async def generate(model, config):
        if config.thinking_config is not None:
            raise RuntimeError("400 INVALID_ARGUMENT: unsupported thinking setting")
        return SimpleNamespace(text="OK")

    client, _ = _discovery_client([], generate)
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: client)
    chosen = await gemini.warm_up(Settings(gemini_api_key="k", gemini_model="gemini-3-flash"))
    assert chosen is not None
    assert gemini._preferred_variant[chosen] > 0  # remembered the variant that worked


async def test_warm_up_without_key_or_working_model_is_a_safe_no_op(monkeypatch) -> None:
    assert await gemini.warm_up(Settings()) is None

    async def generate(model, config):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    client, _ = _discovery_client([], generate)
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: client)
    assert await gemini.warm_up(Settings(gemini_api_key="k")) is None
    assert gemini.available_models("gemini-2.5-flash")[0] == "gemini-2.5-flash"  # nothing promoted


def test_app_starts_warm_up_only_when_genai_is_enabled(monkeypatch) -> None:
    from starlette.testclient import TestClient

    from backend import main

    calls: list[Settings] = []

    async def fake_warm_up(settings: Settings) -> None:
        calls.append(settings)

    monkeypatch.setattr(gemini, "warm_up", fake_warm_up)
    with TestClient(main.app):
        pass
    assert calls == []  # tests run without a Gemini key

    monkeypatch.setattr(main, "settings", Settings(gemini_api_key="k"))
    with TestClient(main.app):
        pass
    assert len(calls) == 1


async def test_requests_wait_for_a_running_warm_up(monkeypatch) -> None:
    import asyncio

    from google.genai import types

    async def generate(model, config):
        if model != "gemini-flash-lite-latest":
            await asyncio.sleep(5)  # overloaded models would eat the budget
        return SimpleNamespace(text="OK")

    client, calls = _discovery_client([], generate)
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: client)
    monkeypatch.setattr(gemini, "WARMUP_TIMEOUT_SECONDS", 0.3)
    settings = Settings(gemini_api_key="k", gemini_model="gemini-flash-latest", genai_timeout_seconds=1, genai_budget_seconds=20)
    gemini.start_warm_up(settings)  # request arrives while warm-up is running
    result = await gemini.generate_text(client, [], types.GenerateContentConfig(), settings)
    assert result is not None and result.model == "gemini-flash-lite-latest"
    request_calls = calls[calls.index("gemini-flash-lite-latest") + 1 :]
    assert "gemini-flash-lite-latest" in request_calls  # went straight to the warm-up winner


async def test_await_warm_up_is_a_no_op_without_a_task() -> None:
    await gemini._await_warm_up(1.0)  # returns immediately, no error


async def test_warm_up_stops_at_the_first_success(monkeypatch) -> None:
    import asyncio
    import time

    async def generate(model, config):
        if model == "gemini-flash-lite-latest":
            return SimpleNamespace(text="OK")
        await asyncio.sleep(5)  # slow models must not delay the warm-up
        return SimpleNamespace(text="OK")

    client, _ = _discovery_client([], generate)
    monkeypatch.setattr(gemini, "get_genai_client", lambda _s: client)
    started = time.monotonic()
    chosen = await gemini.warm_up(Settings(gemini_api_key="k", gemini_model="gemini-flash-latest"))
    assert chosen == "gemini-flash-lite-latest"
    assert time.monotonic() - started < 2.0
