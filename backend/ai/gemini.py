"""
Google Gemini plumbing: client creation, the model fallback chain, and call-status tracking.

- The API key is read only from the server environment; it is never accepted from browsers.
- Every call goes through `generate_text`, which walks the fallback chain (configured model, then
  stable aliases) when a model is missing or temporarily unavailable, and records a coarse,
  non-sensitive outcome for `/api/health` (category, HTTP code and exception class only).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache

from google import genai
from google.genai import types

from backend.config import Settings
from backend.models import GenAICallStatus

logger = logging.getLogger("uaqa.genai")

FALLBACK_MODEL = "gemini-flash-latest"
_FALLBACK_CHAIN = (FALLBACK_MODEL, "gemini-flash-lite-latest", "gemini-2.5-flash")

# Categories after which the next model in the chain is tried instead of giving up.
# Free-tier quotas are counted per model, so a quota error is also worth trying the next model.
NEXT_MODEL_REASONS = frozenset({"model_not_found", "unavailable", "quota"})
# Pause before the single same-model retry on a transient "unavailable" error.
UNAVAILABLE_RETRY_DELAY_SECONDS = 1.0
# Circuit breaker: a model that times out, is overloaded or is missing is skipped for this long,
# so only the first request after a failure pays the cost and later requests go straight to a
# healthy model in the chain.
MODEL_COOLDOWN_SECONDS = 600.0
_cooldown_until: dict[str, float] = {}
# The model that answered most recently is tried first next time ("sticky winner"): free-tier
# capacity differs a lot between models, and this keeps steady-state replies on the one that works.
_last_good_model: str | None = None

# Model discovery: ask the API which Flash models this key can use, so retired names never strand us.
DISCOVERY_TTL_SECONDS = 6 * 3600.0
DISCOVERY_RETRY_SECONDS = 300.0
MAX_DISCOVERED_MODELS = 4
DISCOVERY_TIMEOUT_SECONDS = 5.0
_NON_TEXT_MODEL_MARKERS = ("image", "tts", "audio", "live", "embedding", "robotics", "computer-use", "exp")
_discovered: tuple[float, tuple[str, ...]] | None = None
# Outcome of the last discovery: "ok (<n> listed)" or "failed: <ExceptionClass>" (never a raw message).
_discovery_note: str = "not_run"

SAFETY_SETTINGS = [
    types.SafetySetting(category=category, threshold=types.HarmBlockThreshold.BLOCK_MEDIUM_AND_ABOVE)
    for category in (
        types.HarmCategory.HARM_CATEGORY_HARASSMENT,
        types.HarmCategory.HARM_CATEGORY_HATE_SPEECH,
        types.HarmCategory.HARM_CATEGORY_SEXUALLY_EXPLICIT,
        types.HarmCategory.HARM_CATEGORY_DANGEROUS_CONTENT,
    )
]

_AUTH_MARKERS = ("API_KEY", "API KEY", "PERMISSION_DENIED", "UNAUTHENTICATED")
_QUOTA_MARKERS = ("RESOURCE_EXHAUSTED", "QUOTA")
_UNAVAILABLE_MARKERS = ("INTERNAL", "UNAVAILABLE", "OVERLOADED", "DEADLINE_EXCEEDED")
# Google's 404 wording; a bare "is not supported" also appears in 400s for unsupported *settings*.
_MODEL_MISSING_MARKERS = ("NOT_FOUND", "NOT SUPPORTED FOR GENERATECONTENT")


@dataclass(frozen=True)
class GenAIStatus:
    """
    Outcome of the most recent Gemini call. `reason` is a category, never a raw error message.

    state: ok | degraded | not_yet_called
    reason: auth | quota | model_not_found | unavailable | invalid_request | timeout |
            empty_response | invalid_response | unknown
    """

    state: str = "not_yet_called"
    reason: str | None = None
    model: str | None = None
    checked_at: str | None = None
    error_code: int | None = None
    error_type: str | None = None


_status = GenAIStatus()


def _has_status_code(text: str, *codes: int) -> bool:
    return any(re.search(rf"\b{code}\b", text) for code in codes)


def error_code_of(exc: BaseException) -> int | None:
    """HTTP status carried by an SDK error (`google.genai.errors.APIError.code`), if any."""
    code = getattr(exc, "code", None)
    if isinstance(code, int) and not isinstance(code, bool):
        return code
    return None


def classify_error(exc: BaseException) -> str:
    """Map an SDK error to a safe, coarse category suitable for a public health endpoint."""
    code = error_code_of(exc)
    text = str(exc).upper()
    if code == 404 or _has_status_code(text, 404) or any(m in text for m in _MODEL_MISSING_MARKERS):
        return "model_not_found"
    if code in (401, 403) or _has_status_code(text, 401, 403) or any(m in text for m in _AUTH_MARKERS):
        return "auth"
    if code == 429 or _has_status_code(text, 429) or any(m in text for m in _QUOTA_MARKERS):
        return "quota"
    if (code is not None and code >= 500) or _has_status_code(text, 500, 502, 503, 504):
        return "unavailable"
    if any(m in text for m in _UNAVAILABLE_MARKERS):
        return "unavailable"
    if code == 400 or _has_status_code(text, 400) or "INVALID_ARGUMENT" in text:
        return "invalid_request"
    return "unknown"


def record_status(state: str, reason: str | None = None, model: str | None = None, exc: BaseException | None = None) -> None:
    """Remember the latest call outcome (exception class and HTTP code only, never its message)."""
    global _status
    _status = GenAIStatus(
        state=state,
        reason=reason,
        model=model,
        checked_at=datetime.now(UTC).isoformat(timespec="seconds"),
        error_code=error_code_of(exc) if exc is not None else None,
        error_type=type(exc).__name__ if exc is not None else None,
    )


def genai_status() -> GenAICallStatus:
    """Latest Gemini call outcome for `/api/health` (`genai.last_call`)."""
    return {
        "state": _status.state,
        "reason": _status.reason,
        "model": _status.model,
        "checked_at": _status.checked_at,
        "error_code": _status.error_code,
        "error_type": _status.error_type,
    }


@lru_cache(maxsize=4)
def _get_client(api_key: str | None, use_vertex: bool, project: str | None, location: str) -> genai.Client:
    if api_key:
        # v1beta serves every current Gemini model and the -latest aliases; the SDK default (v1) does not.
        return genai.Client(api_key=api_key, http_options=types.HttpOptions(api_version="v1beta"))
    return genai.Client(vertexai=True, project=project, location=location)


def get_genai_client(settings: Settings) -> genai.Client | None:
    """Shared Gemini client for the configured auth mode, or None when GenAI is not configured."""
    if not settings.genai_enabled:
        return None
    return _get_client(settings.gemini_api_key, settings.use_vertex_ai, settings.gcp_project, settings.gcp_location)


def thinking_options(model: str) -> list[types.ThinkingConfig]:
    """
    Light "thinking" settings to try, fastest first. Grounded advice doesn't need extended
    reasoning, and a model's default (heavy) thinking took 4–15 s per reply on free hosting.

    Support differs by generation and was observed live: Gemini 3.x Flash rejects the MINIMAL
    level with a 400, so LOW comes first, then a zero thinking budget (the 2.5-era parameter).
    Rejections return in well under a second, so trying the next option is cheap.
    """
    if "2.5" in model:
        return [types.ThinkingConfig(thinking_budget=0)]
    return [
        types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW),
        types.ThinkingConfig(thinking_budget=0),
    ]


def config_for_model(model: str, config: types.GenerateContentConfig) -> types.GenerateContentConfig:
    """The caller's config with the model's preferred (first) light thinking setting applied."""
    return config.model_copy(update={"thinking_config": thinking_options(model)[0]})


def _model_version(name: str) -> float:
    match = re.search(r"gemini-(\d+(?:\.\d+)?)", name)
    return float(match.group(1)) if match else 0.0


def rank_discovered(names: list[str]) -> list[str]:
    """
    Order usable Flash models: stable before preview, full Flash before Lite, newest version first.
    Non-text models (image, audio, embeddings, …) are dropped.
    """
    usable = {n for n in names if "flash" in n and not any(m in n for m in _NON_TEXT_MODEL_MARKERS)}
    return sorted(usable, key=lambda n: ("preview" in n, "lite" in n, -_model_version(n), n))[:MAX_DISCOVERED_MODELS]


async def discover_models(client: genai.Client, now: float | None = None) -> list[str]:
    """
    Flash models this key can call with generateContent, ranked by `rank_discovered`. Cached for
    six hours; a failed lookup is retried after five minutes and never breaks a request.
    """
    global _discovered
    now = time.monotonic() if now is None else now
    if _discovered is not None and now < _discovered[0]:
        return list(_discovered[1])
    global _discovery_note
    names: list[str] = []
    expires = now + DISCOVERY_TTL_SECONDS
    try:
        pager = await asyncio.wait_for(client.aio.models.list(), timeout=DISCOVERY_TIMEOUT_SECONDS)
        async for model in pager:
            if "generateContent" in (model.supported_actions or []):
                names.append((model.name or "").removeprefix("models/"))
    except Exception as exc:  # discovery is best-effort; the static fallback chain still applies
        logger.warning(
            "Gemini model discovery failed (%s: %s); using the static fallback chain.", type(exc).__name__, str(exc)[:200]
        )
        expires = now + DISCOVERY_RETRY_SECONDS
        _discovery_note = f"failed: {type(exc).__name__}"
    else:
        _discovery_note = f"ok ({len(names)} listed)"
    ranked = rank_discovered(names)
    _discovered = (expires, tuple(ranked))
    return ranked


def discovered_models() -> list[str]:
    """Most recently discovered usable models (for the health endpoint); empty before the first call."""
    return list(_discovered[1]) if _discovered else []


def discovery_note() -> str:
    """Outcome of the most recent model discovery, safe to expose publicly."""
    return _discovery_note


def reset_discovery() -> None:
    """Forget discovered models (used by tests)."""
    global _discovered
    global _discovery_note
    _discovered = None
    _discovery_note = "not_run"


def candidate_models(configured: str, discovered: list[str] | tuple[str, ...] = ()) -> list[str]:
    """Configured model, then discovered models, then static fallbacks, without duplicates."""
    return list(dict.fromkeys((configured, *discovered, *_FALLBACK_CHAIN)))


def trip_breaker(model: str, now: float | None = None) -> None:
    """Skip `model` for MODEL_COOLDOWN_SECONDS after it failed in a way that will likely repeat."""
    _cooldown_until[model] = (time.monotonic() if now is None else now) + MODEL_COOLDOWN_SECONDS


def reset_breakers() -> None:
    """Forget all cooling-down models and the last working model (used by tests and on configuration changes)."""
    global _last_good_model
    _cooldown_until.clear()
    _last_good_model = None


def available_models(configured: str, now: float | None = None, discovered: list[str] | tuple[str, ...] = ()) -> list[str]:
    """
    Candidate models not currently cooling down. If every model is cooling down, return the full
    chain anyway: trying again is better than refusing outright.
    """
    now = time.monotonic() if now is None else now
    models = candidate_models(configured, discovered)
    if _last_good_model in models:
        models = [_last_good_model, *(m for m in models if m != _last_good_model)]
    ready = [m for m in models if _cooldown_until.get(m, 0.0) <= now]
    return ready or models


@dataclass(frozen=True)
class GeminiText:
    """Non-empty text returned by a Gemini model."""

    model: str
    text: str


# Which request variant (index into request_variants) last worked per model,
# so later requests skip variants the model is known to reject.
_preferred_variant: dict[str, int] = {}

# Short trail of recent attempts (model, request variant, outcome category, seconds) for
# /api/health, so a failing chain can be diagnosed without server logs. Never holds messages.
_attempts: deque[dict[str, object]] = deque(maxlen=12)


def _log_attempt(model: str, variant: int, outcome: str, started: float, loop: asyncio.AbstractEventLoop) -> None:
    _attempts.append({"model": model, "variant": variant, "outcome": outcome, "seconds": round(loop.time() - started, 1)})


def recent_attempts() -> list[dict[str, object]]:
    """Most recent Gemini attempts, oldest first (categories and timings only)."""
    return list(_attempts)


def request_variants(model: str, config: types.GenerateContentConfig) -> list[types.GenerateContentConfig]:
    """
    Progressively simpler versions of a request, tried in order when a model answers 400.

    1. the caller's config with each light thinking setting the model may accept (fastest first);
    2. the caller's config without a thinking setting (the model's default thinking);
    3. minimal: only the grounding instruction, token cap and output format (no sampling or safety
       overrides), for models that reject newer or optional fields.
    """
    minimal = types.GenerateContentConfig(
        system_instruction=config.system_instruction,
        max_output_tokens=config.max_output_tokens,
        response_mime_type=config.response_mime_type,
        response_json_schema=config.response_json_schema,
    )
    variants: list[types.GenerateContentConfig] = []
    light = [config.model_copy(update={"thinking_config": t}) for t in thinking_options(model)]
    for candidate in (*light, config, minimal):
        if all(candidate != existing for existing in variants):
            variants.append(candidate)
    return variants


def reset_preferred_variants() -> None:
    """Forget which request variants worked and the attempt trail (used by tests)."""
    _preferred_variant.clear()
    _attempts.clear()


async def generate_text(
    client: genai.Client,
    contents: list[types.Content],
    config: types.GenerateContentConfig,
    settings: Settings,
) -> GeminiText | None:
    """
    Generate text, walking the model fallback chain within an overall time budget. Returns None (the
    caller then uses its local engine) when no model answers usefully in time.

    Per model: a 400 moves to a simpler request variant; an "unavailable" error is retried once after
    a short pause; a missing, overloaded, quota-limited or timed-out model trips its circuit breaker
    and the next model is tried. The whole attempt never exceeds `genai_budget_seconds`.
    """
    loop = asyncio.get_running_loop()
    deadline = loop.time() + settings.genai_budget_seconds
    # Right after a restart, let the warm-up finish (bounded) so we start with a model known to answer.
    await _await_warm_up(min(WARMUP_TIMEOUT_SECONDS + 1.0, settings.genai_budget_seconds - 8.0))
    discovered = await discover_models(client)
    for model in available_models(settings.gemini_model, discovered=discovered):
        variants = request_variants(model, config)
        variant = min(_preferred_variant.get(model, 0), len(variants) - 1)
        retried_unavailable = False
        while True:
            remaining = deadline - loop.time()
            if remaining <= 1.0:
                logger.warning("Gemini time budget (%.0fs) used up; using local engine.", settings.genai_budget_seconds)
                record_status("degraded", "timeout", model)
                return None
            started = loop.time()
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(model=model, contents=contents, config=variants[variant]),
                    timeout=min(settings.genai_timeout_seconds, remaining),
                )
                text = (response.text or "").strip()
            except TimeoutError as exc:
                _log_attempt(model, variant, "timeout", started, loop)
                logger.warning("Gemini (%s) did not answer in time; trying the next model.", model)
                record_status("degraded", "timeout", model, exc)
                trip_breaker(model)
                break
            except Exception as exc:  # SDK raises several error types; never fail the user request.
                # The API key travels in a request header, so it never appears in SDK error messages.
                reason = classify_error(exc)
                _log_attempt(model, variant, reason, started, loop)
                logger.warning(
                    "Gemini (%s, request variant %d) failed [%s, code=%s] (%s: %s).",
                    model,
                    variant,
                    reason,
                    error_code_of(exc),
                    type(exc).__name__,
                    str(exc)[:300],
                )
                record_status("degraded", reason, model, exc)
                if reason == "invalid_request" and variant + 1 < len(variants):
                    variant += 1  # the model rejected a field: retry with a simpler request
                    continue
                if reason == "unavailable" and not retried_unavailable:
                    retried_unavailable = True
                    await asyncio.sleep(min(UNAVAILABLE_RETRY_DELAY_SECONDS, max(0.0, remaining - 1.0)))
                    continue
                if reason in NEXT_MODEL_REASONS:
                    trip_breaker(model)
                    break  # try the next candidate model
                return None

            _log_attempt(model, variant, "ok" if text else "empty_response", started, loop)
            if not text:
                logger.info("Gemini (%s) returned no text (possibly safety-blocked); using local engine.", model)
                record_status("degraded", "empty_response", model)
                return None
            global _last_good_model
            _preferred_variant[model] = variant
            _last_good_model = model
            record_status("ok", None, model)
            return GeminiText(model=model, text=text)

    logger.warning("No configured Gemini model is available; using local engine.")
    return None


WARMUP_TIMEOUT_SECONDS = 10.0
_warmup_task: asyncio.Task[str | None] | None = None
WARMUP_MAX_MODELS = 6
_WARMUP_PROMPT = [types.Content(role="user", parts=[types.Part.from_text(text="Reply with OK.")])]


async def _probe_model(client: genai.Client, model: str, loop: asyncio.AbstractEventLoop) -> tuple[str, int, float] | None:
    """Send one tiny request, walking the request variants on 400s. Returns (model, variant, seconds) or None."""
    variants = request_variants(model, types.GenerateContentConfig(max_output_tokens=16))
    for variant, config in enumerate(variants):
        started = loop.time()
        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(model=model, contents=_WARMUP_PROMPT, config=config),
                timeout=WARMUP_TIMEOUT_SECONDS,
            )
        except TimeoutError:
            _log_attempt(model, variant, "warmup_timeout", started, loop)
            return None
        except Exception as exc:  # warm-up must never fail startup
            reason = classify_error(exc)
            _log_attempt(model, variant, f"warmup_{reason}", started, loop)
            if reason == "invalid_request":
                continue  # try a simpler request for this model
            return None
        seconds = loop.time() - started
        _log_attempt(model, variant, "warmup_ok" if (response.text or "").strip() else "warmup_empty", started, loop)
        return (model, variant, seconds) if (response.text or "").strip() else None
    return None


async def warm_up(settings: Settings) -> str | None:
    """
    Probe the candidate models in parallel once at startup and make the fastest working one the first
    choice, so the first user request after a restart doesn't wait on overloaded models. Never raises;
    returns the chosen model (or None when GenAI is off or nothing answered).
    """
    global _last_good_model
    client = get_genai_client(settings)
    if client is None:
        return None
    try:
        loop = asyncio.get_running_loop()
        discovered = await discover_models(client)
        candidates = available_models(settings.gemini_model, discovered=discovered)[:WARMUP_MAX_MODELS]
        probes = [asyncio.create_task(_probe_model(client, m, loop)) for m in candidates]
        winner: tuple[str, int, float] | None = None
        try:
            # The first probe to succeed is by definition the fastest; stop there and save quota.
            for finished in asyncio.as_completed(probes):
                result = await finished
                if result is not None:
                    winner = result
                    break
        finally:
            for probe in probes:
                probe.cancel()
        if winner is None:
            logger.warning("Gemini warm-up: no model answered; the request-time fallback chain still applies.")
            return None
        model, variant, seconds = winner
        _last_good_model = model
        _preferred_variant[model] = variant
        logger.info("Gemini warm-up: %s answered fastest (%.1fs); using it first.", model, seconds)
        return model
    except Exception as exc:  # pragma: no cover - defensive: startup must not fail because of GenAI
        logger.warning("Gemini warm-up failed (%s); continuing without it.", type(exc).__name__)
        return None


def start_warm_up(settings: Settings) -> asyncio.Task[str | None] | None:
    """Start the warm-up in the background (from the app lifespan); requests briefly await it."""
    global _warmup_task
    if not settings.genai_enabled:
        return None
    _warmup_task = asyncio.create_task(warm_up(settings))
    return _warmup_task


async def _await_warm_up(max_wait: float) -> None:
    """If the startup warm-up is still running, wait for it (bounded) so this request uses its winner."""
    task = _warmup_task
    if task is None or task.done() or max_wait <= 0:
        return
    # A slow or failed warm-up just means this request uses the normal fallback chain.
    with contextlib.suppress(Exception):
        await asyncio.wait_for(asyncio.shield(task), timeout=max_wait)


def reset_warm_up() -> None:
    """Forget the warm-up task (used by tests)."""
    global _warmup_task
    _warmup_task = None
