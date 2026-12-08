"""
Diagnose Gemini connectivity step by step, using the same client and request settings as the app.

Usage (PowerShell, key entered at a hidden prompt, never stored):

    $env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Gemini API key' -AsSecureString)).Password
    .\\.venv\\Scripts\\python -m scripts.diagnose_gemini

For each candidate model it sends a tiny request, then adds one app setting at a time
(system instruction, sampling limits, safety settings, thinking setting, JSON schema),
and prints which step Google rejects and its error message. Error messages from the API
never contain the key, so the output is safe to share. Uses roughly 20 short requests.
"""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Callable

from google import genai
from google.genai import types

from backend.ai import gemini
from backend.ai.prompts import BRIEFING_RESPONSE_SCHEMA
from backend.config import Settings

PROMPT = [types.Content(role="user", parts=[types.Part.from_text(text="Reply with the single word OK.")])]

Step = tuple[str, Callable[[str], types.GenerateContentConfig]]

STEPS: list[Step] = [
    ("1 bare request", lambda _m: types.GenerateContentConfig()),
    ("2 + system instruction", lambda _m: types.GenerateContentConfig(system_instruction="You are a concise assistant.")),
    (
        "3 + temperature & token cap",
        lambda _m: types.GenerateContentConfig(system_instruction="Be concise.", temperature=0.4, max_output_tokens=2048),
    ),
    (
        "4 + safety settings",
        lambda _m: types.GenerateContentConfig(
            system_instruction="Be concise.", temperature=0.4, max_output_tokens=2048, safety_settings=gemini.SAFETY_SETTINGS
        ),
    ),
    (
        "5 + thinking setting (as the app sends it)",
        lambda m: gemini.config_for_model(
            m,
            types.GenerateContentConfig(
                system_instruction="Be concise.", temperature=0.4, max_output_tokens=2048, safety_settings=gemini.SAFETY_SETTINGS
            ),
        ),
    ),
    (
        "6 + JSON schema (daily briefing)",
        lambda _m: types.GenerateContentConfig(
            system_instruction="Return a clean-air briefing as JSON.",
            temperature=0.3,
            max_output_tokens=2048,
            safety_settings=gemini.SAFETY_SETTINGS,
            response_mime_type="application/json",
            response_json_schema=BRIEFING_RESPONSE_SCHEMA,
        ),
    ),
]


def _describe_error(exc: BaseException) -> str:
    code = gemini.error_code_of(exc)
    message = " ".join(str(exc).split())[:400]
    return f"{type(exc).__name__} code={code} [{gemini.classify_error(exc)}] {message}"


def _client(settings: Settings) -> genai.Client:
    client = gemini.get_genai_client(settings)
    if client is None:
        raise RuntimeError("GEMINI_API_KEY is not set")
    return client


async def _list_models(settings: Settings) -> list[str]:
    client = _client(settings)
    print("== Listing models available to this key ==")
    try:
        pager = await client.aio.models.list()
        names = [(m.name or "").removeprefix("models/") async for m in pager if "generateContent" in (m.supported_actions or [])]
    except Exception as exc:  # report everything the API says
        print(f"   FAILED: {_describe_error(exc)}")
        return []
    flash = [n for n in names if "flash" in n]
    print(f"   {len(names)} models support generateContent; Flash models: {', '.join(flash) or '(none)'}")
    print(f"   App would rank them: {', '.join(gemini.rank_discovered(names)) or '(none)'}")
    return gemini.rank_discovered(names)


async def _try_model(settings: Settings, model: str) -> bool:
    """Run every step for one model. Returns False when the key itself is rejected (no point continuing)."""
    client = _client(settings)
    print(f"\n== Model: {model} ==")
    for label, build in STEPS:
        started = time.monotonic()
        try:
            response = await asyncio.wait_for(
                client.aio.models.generate_content(model=model, contents=PROMPT, config=build(model)), timeout=40
            )
            text = " ".join((response.text or "").split())[:60]
            print(f"   OK    {label:44s} {time.monotonic() - started:5.1f}s  reply: {text or '(empty)'}")
        except TimeoutError:
            print(f"   SLOW  {label:44s} no reply within 40s")
        except Exception as exc:
            print(f"   FAIL  {label:44s} {_describe_error(exc)}")
            if gemini.classify_error(exc) == "auth":
                print()
                print(">> Google rejects the API key itself (invalid, restricted or for the wrong API).")
                print(">> Create a new key at https://aistudio.google.com/apikey and set it again.")
                return False
    return True


async def main() -> None:
    """Run the step-by-step diagnosis for the configured model, the fallbacks and the best discovered models."""
    if not os.getenv("GEMINI_API_KEY"):
        print("GEMINI_API_KEY is not set in this terminal. Set it first (see the usage at the top of this file).")
        return
    settings = Settings(
        gemini_api_key=os.environ["GEMINI_API_KEY"].strip(), gemini_model=os.getenv("GEMINI_MODEL", "gemini-flash-latest")
    )
    discovered = await _list_models(settings)
    for model in list(dict.fromkeys([*gemini.candidate_models(settings.gemini_model), *discovered[:2]])):
        if not await _try_model(settings, model):
            break
    print("\nDone. Copy everything above and share it; it contains no API key.")


if __name__ == "__main__":
    asyncio.run(main())
