"""
Storage contract shared by every persistence backend, plus backend-independent helpers.

A backend is any object satisfying :class:`StorageBackend`; the package facade
(``backend.services.storage``) delegates to whichever one the settings select.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from backend.models import CommunityReport, HouseholdProfile, ReportInput, TrackerAction, TrackerState

SEED_REPORTS_PATH = Path(__file__).resolve().parents[2] / "data" / "seed_reports.json"
REPORT_LIST_LIMIT = 40
RECENT_LOG_LIMIT = 12
REPORT_TIME_FORMAT = "%Y-%m-%d %H:%M"
MAX_SAFE_INTEGER = 2**53 - 1
"""Largest integer a JavaScript client can represent exactly; report ids must not exceed it."""


class StorageBackend(Protocol):
    """Operations the API layer needs from a persistence backend. All methods are synchronous."""

    def init_db(self) -> None:
        """Prepare the store (schema, seed data). Must be idempotent."""
        ...

    def get_profile(self, client_id: str) -> HouseholdProfile:
        """Stored profile for a client layered over the defaults."""
        ...

    def save_profile(self, client_id: str, profile: HouseholdProfile) -> HouseholdProfile:
        """Merge validated profile fields into the stored profile and return the result."""
        ...

    def get_tracker_state(self, client_id: str, today: date | None = None) -> TrackerState:
        """Totals, today's completed ids, streak and recent logs for a client."""
        ...

    def log_completed_action(self, client_id: str, action: TrackerAction, today: date | None = None) -> TrackerState:
        """Toggle an action for today and return the refreshed tracker state."""
        ...

    def list_community_reports(self, city: str | None = None) -> list[CommunityReport]:
        """Latest reports with the requested city's reports first."""
        ...

    def add_community_report(self, report: ReportInput) -> list[CommunityReport]:
        """Store a validated report and return the list ranked for its city."""
        ...

    def upvote_community_report(self, client_id: str, report_id: int, city: str | None = None) -> list[CommunityReport]:
        """Count at most one upvote per client per report; unknown ids are ignored."""
        ...


class SeedReport(ReportInput):
    """A starter community report as stored in ``backend/data/seed_reports.json``."""

    upvotes: int
    hours_ago: int


def compute_streak(active_dates: set[str], today: date) -> int:
    """Consecutive days with at least one action, ending today (or yesterday if none yet today)."""
    day = today if today.isoformat() in active_dates else today - timedelta(days=1)
    streak = 0
    while day.isoformat() in active_dates:
        streak += 1
        day -= timedelta(days=1)
    return streak


@lru_cache(maxsize=1)
def _load_seed_file() -> tuple[SeedReport, ...]:
    with SEED_REPORTS_PATH.open(encoding="utf-8") as fh:
        raw = json.load(fh)
    return tuple(
        SeedReport(
            city=str(r["city"]),
            neighborhood=str(r["neighborhood"]),
            report_type=str(r["report_type"]),
            severity=str(r["severity"]),
            description=str(r["description"]),
            author=str(r["author"]),
            upvotes=int(r["upvotes"]),
            hours_ago=int(r["hours_ago"]),
        )
        for r in raw
    )


def load_seed_reports() -> list[SeedReport]:
    """Starter community reports shared by every backend (a fresh list each call)."""
    return [SeedReport(**r) for r in _load_seed_file()]


def seed_created_at(seed: SeedReport, now: datetime) -> datetime:
    """Creation time of a seed report: ``hours_ago`` before ``now``."""
    return now - timedelta(hours=seed["hours_ago"])


def city_first(reports: list[CommunityReport], city: str | None) -> list[CommunityReport]:
    """Stable re-order putting reports for ``city`` (case-insensitive) first; others keep their order."""
    wanted = (city or "").strip().lower()
    if not wanted:
        return reports
    return sorted(reports, key=lambda r: r["city"].lower() != wanted)
