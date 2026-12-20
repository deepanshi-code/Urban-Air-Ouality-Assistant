"""
Shared pytest fixtures.

Environment is fixed *before* backend modules are imported so tests are hermetic:
no network calls (AQ_OFFLINE), no Gemini key, and an isolated temporary SQLite DB.
"""

from __future__ import annotations

import os
import tempfile
import uuid
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="uaqa-tests-"))
os.environ["AQ_OFFLINE"] = "1"
os.environ["DB_PATH"] = str(_TMP_DIR / "test.db")
os.environ.pop("GEMINI_API_KEY", None)
os.environ.pop("GOOGLE_GENAI_USE_VERTEXAI", None)
os.environ.pop("ALLOWED_ORIGINS", None)

import pytest  # noqa: E402
from starlette.testclient import TestClient  # noqa: E402

from backend import main  # noqa: E402
from backend.ai import briefing, gemini  # noqa: E402
from backend.services import air_data  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_state() -> None:
    air_data.clear_caches()
    briefing.clear_cache()
    gemini.reset_breakers()
    gemini.reset_discovery()
    gemini.reset_preferred_variants()
    gemini.reset_warm_up()
    main.general_limiter.reset()
    main.chat_limiter.reset()


@pytest.fixture
def client() -> TestClient:
    with TestClient(main.app) as test_client:
        yield test_client


@pytest.fixture
def client_id() -> str:
    return str(uuid.uuid4())


@pytest.fixture
def headers(client_id: str) -> dict[str, str]:
    return {"X-Client-Id": client_id}


@pytest.fixture
async def delhi() -> dict:
    return await air_data.fetch_air_quality(city="New Delhi")
