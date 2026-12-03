"""
Google Gemini plumbing: client creation, the model fallback chain, and call-status tracking.

- The API key is read only from the server environment; it is never accepted from browsers.
- Every call goes through `generate_text`, which walks the fallback chain (configured model, then
  stable aliases) when a model is missing or temporarily unavailable, and records a coarse,
  non-sensitive outcome for `/api/health` (category, HTTP code and exception class only).
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache

from google import genai
from google.genai import types

from backend.config import Settings
from backend.models import GenAICallStatus

logger = logging.getLogger("uaqa.genai")

FALLBACK_MODEL = "gemini-flash-latest"
_FALLBACK_CHAIN = ("gemini-2.5-flash", FALLBACK_MODEL)

# Categories after which the next model in the chain is tried instead of giving up.
NEXT_MODEL_REASONS = frozenset({"model_not_found", "unavailable"})
# Pause before the single same-model retry on a transient "unavailable" error.
UNAVAILABLE_RETRY_DELAY_SECONDS = 1.0
# Circuit breaker: a model that times out, is overloaded or is missing is skipped for this long,
# so only the first request after a failure pays the cost and later requests go straight to a
# healthy model in the chain.
MODEL_COOLDOWN_SECONDS = 600.0
_cooldown_until: dict[str, float] = {}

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
_MODEL_MISSING_MARKERS = ("NOT_FOUND", "IS NOT SUPPORTED")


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


def config_for_model(model: str, config: types.GenerateContentConfig) -> types.GenerateContentConfig:
    """
    Disable "thinking" on 2.5 Flash models: grounded advice doesn't need extended reasoning, and
    thinking adds many seconds of latency (it caused timeouts on the free hosting tier).
    Other models keep their defaults because not all of them accept a zero thinking budget.
    """
    if "2.5-flash" in model:
        return config.model_copy(update={"thinking_config": types.ThinkingConfig(thinking_budget=0)})
    return config


def candidate_models(configured: str) -> list[str]:
    """Configured model first, then stable fallbacks (guards against model retirement), without duplicates."""
    return list(dict.fromkeys((configured, *_FALLBACK_CHAIN)))


def trip_breaker(model: str, now: float | None = None) -> None:
    """Skip `model` for MODEL_COOLDOWN_SECONDS after it failed in a way that will likely repeat."""
    _cooldown_until[model] = (time.monotonic() if now is None else now) + MODEL_COOLDOWN_SECONDS


def reset_breakers() -> None:
    """Forget all cooling-down models (used by tests and on configuration changes)."""
    _cooldown_until.clear()


def available_models(configured: str, now: float | None = None) -> list[str]:
    """
    Candidate models not currently cooling down. If every model is cooling down, return the full
    chain anyway: trying again is better than refusing outright.
    """
    now = time.monotonic() if now is None else now
    models = candidate_models(configured)
    ready = [m for m in models if _cooldown_until.get(m, 0.0) <= now]
    return ready or models


@dataclass(frozen=True)
class GeminiText:
    """Non-empty text returned by a Gemini model."""

    model: str
    text: str


async def generate_text(
    client: genai.Client,
    contents: list[types.Content],
    config: types.GenerateContentConfig,
    settings: Settings,
) -> GeminiText | None:
    """
    Generate text, walking the model fallback chain. Returns None (caller uses its local engine) on
    timeout, auth/quota/request errors, empty or blocked answers, or when every model is unavailable.

    A missing model moves straight to the next candidate; an "unavailable" (5xx/overloaded) model is
    retried once after a short pause before moving on; a timed-out model moves on as well. Each of
    those trips the model's circuit breaker so following requests skip it for a while.
    """
    for model in available_models(settings.gemini_model):
        for attempt in range(2):
            try:
                response = await asyncio.wait_for(
                    client.aio.models.generate_content(model=model, contents=contents, config=config_for_model(model, config)),
                    timeout=settings.genai_timeout_seconds,
                )
                text = (response.text or "").strip()
            except TimeoutError as exc:
                logger.warning("Gemini (%s) timed out after %.0fs; trying the next model.", model, settings.genai_timeout_seconds)
                record_status("degraded", "timeout", model, exc)
                trip_breaker(model)
                break
            except Exception as exc:  # SDK raises several error types; never fail the user request.
                # The API key travels in a request header, so it never appears in SDK error messages.
                reason = classify_error(exc)
                logger.warning(
                    "Gemini (%s) request failed [%s, code=%s] (%s: %s).",
                    model,
                    reason,
                    error_code_of(exc),
                    type(exc).__name__,
                    str(exc)[:300],
                )
                record_status("degraded", reason, model, exc)
                if reason == "unavailable" and attempt == 0:
                    await asyncio.sleep(UNAVAILABLE_RETRY_DELAY_SECONDS)
                    continue
                if reason in NEXT_MODEL_REASONS:
                    trip_breaker(model)
                    break  # try the next candidate model
                return None

            if not text:
                logger.info("Gemini (%s) returned no text (possibly safety-blocked); using local engine.", model)
                record_status("degraded", "empty_response", model)
                return None
            record_status("ok", None, model)
            return GeminiText(model=model, text=text)

    logger.warning("No configured Gemini model is available; using local engine.")
    return None
