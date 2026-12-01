"""
GenAI Family Air Quality Assistant: public chat entrypoint.

Two modes, selected automatically:
1. Google Gemini (official `google-genai` SDK) — via GEMINI_API_KEY, or via Vertex AI with the
   Cloud Run service account (GOOGLE_GENAI_USE_VERTEXAI=true + GOOGLE_CLOUD_PROJECT). The model
   is grounded with live telemetry, the ML forecast and the household profile (`prompts`), and
   called through the fallback chain in `gemini`.
2. The deterministic local engine (`local_engine`) whenever Gemini is unavailable.

Security: user text is passed as user content (never concatenated into the system instruction),
inputs are length-bounded upstream (backend.validation) and output tokens are capped.
"""

from __future__ import annotations

from google.genai import types

from backend.ai import gemini
from backend.ai.local_engine import local_chat_reply
from backend.ai.prompts import build_system_instruction
from backend.config import Settings, get_settings
from backend.models import AirQualityData, ChatReply, ChatTurn, HouseholdProfile, Language


def to_contents(history: list[ChatTurn], message: str) -> list[types.Content]:
    """Convert validated chat history plus the new message into SDK content turns."""
    contents = [
        types.Content(
            role="model" if turn["role"] == "assistant" else "user",
            parts=[types.Part.from_text(text=turn["content"])],
        )
        for turn in history
    ]
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=message)]))
    return contents


async def generate_assistant_response(
    message: str,
    air_data: AirQualityData,
    profile: HouseholdProfile,
    history: list[ChatTurn] | None = None,
    settings: Settings | None = None,
    language: Language = "en",
) -> ChatReply:
    """Answer with Gemini when configured; otherwise (or on any failure) use the local engine."""
    settings = settings or get_settings()
    local_result = local_chat_reply(message, air_data, profile)
    client = gemini.get_genai_client(settings)
    if client is None:
        return local_result

    config = types.GenerateContentConfig(
        system_instruction=build_system_instruction(air_data, profile, language),
        temperature=0.4,
        # Generous cap: Gemini 2.5+ "thinking" tokens count against this budget.
        max_output_tokens=2048,
        safety_settings=gemini.SAFETY_SETTINGS,
    )
    result = await gemini.generate_text(client, to_contents(history or [], message), config, settings)
    if result is None:
        return local_result
    return {
        **local_result,
        "engine": f"Google Gemini ({result.model}) grounded on live telemetry + ML forecast",
        "reply": result.text,
    }
