"""
Centralised, environment-driven configuration.

All tunables live here so that nothing secret or deployment-specific is hard-coded.
On Google Cloud Run, set these as environment variables (secrets via Secret Manager).
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Literal

APP_VERSION = "2.0.0"
_DEFAULT_DB = Path(__file__).resolve().parent / "data" / "urbanaqi.db"
StorageBackendName = Literal["sqlite", "firestore"]
STORAGE_BACKENDS: tuple[StorageBackendName, ...] = ("sqlite", "firestore")


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


def _env_storage_backend() -> StorageBackendName:
    """Validate ``STORAGE_BACKEND`` so a typo fails at startup instead of silently using SQLite."""
    raw = (os.getenv("STORAGE_BACKEND") or "sqlite").strip().lower()
    for name in STORAGE_BACKENDS:
        if raw == name:
            return name
    raise ValueError(f"STORAGE_BACKEND must be one of {', '.join(STORAGE_BACKENDS)} (got {raw!r}).")


@dataclass(frozen=True)
class Settings:
    """Immutable runtime settings resolved once from the environment."""

    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.5-flash"
    use_vertex_ai: bool = False
    gcp_project: str | None = None
    gcp_location: str = "us-central1"
    allowed_origins: tuple[str, ...] = field(default_factory=tuple)
    db_path: Path = _DEFAULT_DB
    storage_backend: StorageBackendName = "sqlite"
    firestore_database: str = "(default)"
    offline_mode: bool = False
    cache_ttl_seconds: int = 600
    rate_limit_per_minute: int = 90
    chat_rate_limit_per_minute: int = 15
    max_body_bytes: int = 32_768
    genai_timeout_seconds: float = 15.0
    # Upper bound for one whole Gemini attempt (all models and retries) before the local engine answers.
    genai_budget_seconds: float = 20.0

    @property
    def genai_enabled(self) -> bool:
        """Gemini is available via an API key or via Vertex AI service-account auth."""
        return bool(self.gemini_api_key) or (self.use_vertex_ai and bool(self.gcp_project))


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Resolve settings from the environment once per process."""
    origins = tuple(o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip())
    return Settings(
        gemini_api_key=(os.getenv("GEMINI_API_KEY") or "").strip() or None,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        use_vertex_ai=_env_bool("GOOGLE_GENAI_USE_VERTEXAI"),
        gcp_project=os.getenv("GOOGLE_CLOUD_PROJECT") or None,
        gcp_location=os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1"),
        allowed_origins=origins,
        db_path=Path(os.getenv("DB_PATH", str(_DEFAULT_DB))),
        storage_backend=_env_storage_backend(),
        firestore_database=(os.getenv("FIRESTORE_DATABASE") or "").strip() or "(default)",
        offline_mode=_env_bool("AQ_OFFLINE"),
        cache_ttl_seconds=_env_int("CACHE_TTL_SECONDS", 600),
        rate_limit_per_minute=_env_int("RATE_LIMIT_PER_MINUTE", 90),
        chat_rate_limit_per_minute=_env_int("CHAT_RATE_LIMIT_PER_MINUTE", 15),
        max_body_bytes=_env_int("MAX_BODY_BYTES", 32_768),
        genai_timeout_seconds=float(_env_int("GEMINI_TIMEOUT_SECONDS", 15)),
        genai_budget_seconds=float(_env_int("GEMINI_BUDGET_SECONDS", 20)),
    )
