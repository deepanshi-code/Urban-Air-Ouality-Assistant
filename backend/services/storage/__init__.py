"""
Persistence facade: module-level functions that delegate to the configured storage backend.

``STORAGE_BACKEND=sqlite`` (default) keeps data in a local SQLite file; ``STORAGE_BACKEND=firestore``
uses Cloud Firestore so data survives Cloud Run instance restarts. Callers keep using
``from backend.services import storage`` and ``storage.get_profile(...)``; the backend is chosen
lazily on first use, so the Firestore SDK is only imported when it is actually selected.
"""

from __future__ import annotations

import threading
from datetime import date

from backend.config import get_settings
from backend.models import CommunityReport, HouseholdProfile, ReportInput, TrackerAction, TrackerState
from backend.services.storage.base import StorageBackend, compute_streak
from backend.services.storage.sqlite import SqliteStorage

__all__ = [
    "StorageBackend",
    "add_community_report",
    "compute_streak",
    "create_backend",
    "get_backend",
    "get_profile",
    "get_tracker_state",
    "init_db",
    "list_community_reports",
    "log_completed_action",
    "save_profile",
    "set_backend",
    "upvote_community_report",
]

_lock = threading.Lock()
_backend: StorageBackend | None = None


def create_backend(name: str) -> StorageBackend:
    """Instantiate the backend called ``name`` ('sqlite' or 'firestore')."""
    if name == "sqlite":
        return SqliteStorage()
    if name == "firestore":
        # Imported here so SQLite deployments never load the Firestore/gRPC stack.
        from backend.services.storage.firestore import FirestoreStorage

        return FirestoreStorage()
    raise ValueError(f"Unknown storage backend {name!r}; expected 'sqlite' or 'firestore'.")


def get_backend() -> StorageBackend:
    """The active backend, created from ``Settings.storage_backend`` on first use."""
    global _backend
    if _backend is None:
        with _lock:
            if _backend is None:
                _backend = create_backend(get_settings().storage_backend)
    return _backend


def set_backend(backend: StorageBackend | None) -> None:
    """Install a specific backend (tests, scripts); ``None`` re-selects from settings on next use."""
    global _backend
    with _lock:
        _backend = backend


def init_db() -> None:
    """Prepare the active store (schema, starter community reports)."""
    get_backend().init_db()


def get_profile(client_id: str) -> HouseholdProfile:
    """Stored profile for a client layered over the defaults."""
    return get_backend().get_profile(client_id)


def save_profile(client_id: str, profile: HouseholdProfile) -> HouseholdProfile:
    """Merge validated profile fields into the stored profile and return the result."""
    return get_backend().save_profile(client_id, profile)


def get_tracker_state(client_id: str, today: date | None = None) -> TrackerState:
    """Totals, today's completed action ids, streak and recent logs for a client."""
    return get_backend().get_tracker_state(client_id, today)


def log_completed_action(client_id: str, action: TrackerAction, today: date | None = None) -> TrackerState:
    """Toggle a validated action for today and return the refreshed tracker state."""
    return get_backend().log_completed_action(client_id, action, today)


def list_community_reports(city: str | None = None) -> list[CommunityReport]:
    """Latest 40 community reports with the requested city's reports first."""
    return get_backend().list_community_reports(city)


def add_community_report(report: ReportInput) -> list[CommunityReport]:
    """Store a validated report and return the list ranked for its city."""
    return get_backend().add_community_report(report)


def upvote_community_report(client_id: str, report_id: int, city: str | None = None) -> list[CommunityReport]:
    """Count at most one upvote per client per report; unknown ids are a no-op."""
    return get_backend().upvote_community_report(client_id, report_id, city)
