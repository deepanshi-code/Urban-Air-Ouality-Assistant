"""
Google Cloud Firestore (Native mode) persistence, for durable data on Cloud Run.

Data model (every query is a single-field equality filter or a single ``order_by``, so Firestore's
automatic single-field indexes suffice and no composite index has to be deployed):

- ``profiles/{client_id}``: validated profile fields plus ``updated_at``.
- ``actions/{client_id}__{action_id}__{date}``: one document per completed action per day. The
  deterministic id makes the toggle a create-or-delete. Tracker state reads every action of one
  client (``where client_id ==``) and aggregates in Python; per-client data is small.
- ``reports/{id}``: community reports with a numeric ``id`` that is a safe JavaScript integer
  (microsecond timestamp, bumped on collision). Listed by ``order_by(created_ts desc).limit(40)``
  and re-ranked in Python so the requested city comes first.
- ``report_votes/{report_id}__{client_id}``: created with ``create()`` so a second vote by the
  same client fails with ``AlreadyExists`` and is ignored.

Authentication uses Application Default Credentials (the Cloud Run service account; no key files).
The client is created lazily on first use, so importing this module never needs credentials.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from datetime import date, datetime
from functools import lru_cache
from typing import Any, cast
from urllib.parse import quote

from google.api_core.exceptions import AlreadyExists
from google.cloud import firestore

from backend.config import get_settings
from backend.models import CommunityReport, HouseholdProfile, ReportInput, TrackerAction, TrackerLog, TrackerState
from backend.services.profiles import resolve_profile
from backend.services.storage.base import (
    MAX_SAFE_INTEGER,
    RECENT_LOG_LIMIT,
    REPORT_LIST_LIMIT,
    REPORT_TIME_FORMAT,
    city_first,
    compute_streak,
    load_seed_reports,
    seed_created_at,
)

PROFILES = "profiles"
ACTIONS = "actions"
REPORTS = "reports"
REPORT_VOTES = "report_votes"
ID_ATTEMPTS = 8
"""How many consecutive ids to try when a freshly generated report id is already taken."""


@lru_cache(maxsize=1)
def get_client() -> firestore.Client:
    """Process-wide Firestore client using ADC, ``GOOGLE_CLOUD_PROJECT`` and ``FIRESTORE_DATABASE``."""
    settings = get_settings()
    return firestore.Client(project=settings.gcp_project, database=settings.firestore_database)


def _epoch_micros() -> int:
    return time.time_ns() // 1_000


def action_doc_id(client_id: str, action_id: str, completed_date: str) -> str:
    """Deterministic action document id; ``action_id`` is percent-encoded because '/' is illegal in ids."""
    return f"{client_id}__{quote(action_id, safe='')}__{completed_date}"


def vote_doc_id(report_id: int, client_id: str) -> str:
    """Deterministic vote document id: one document per (report, client) pair."""
    return f"{report_id}__{client_id}"


def _to_log(data: Mapping[str, Any]) -> TrackerLog:
    return {
        "id": int(data["seq"]),
        "action_id": str(data["action_id"]),
        "title": str(data["title"]),
        "category": str(data["category"]),
        "city": str(data["city"]),
        "pm25_saved_ugm3": float(data["pm25_saved_ugm3"]),
        "co2_saved_kg": float(data["co2_saved_kg"]),
        "completed_date": str(data["completed_date"]),
        "created_at": str(data["created_at"]),
    }


def _to_report(data: Mapping[str, Any]) -> CommunityReport:
    return {
        "id": int(data["id"]),
        "city": str(data["city"]),
        "neighborhood": str(data["neighborhood"]),
        "report_type": str(data["report_type"]),
        "severity": str(data["severity"]),
        "description": str(data["description"]),
        "author": str(data["author"]),
        "upvotes": int(data["upvotes"]),
        "created_at": str(data["created_at"]),
    }


class FirestoreStorage:
    """:class:`~backend.services.storage.base.StorageBackend` backed by Cloud Firestore."""

    def __init__(self, client: firestore.Client | None = None, clock_us: Callable[[], int] = _epoch_micros) -> None:
        self._client = client
        self._clock_us = clock_us

    @property
    def db(self) -> firestore.Client:
        """The injected client, or the lazily created process-wide one."""
        return self._client or get_client()

    # ---- setup -------------------------------------------------------------------------------

    def init_db(self) -> None:
        """Seed the starter reports if the reports collection is empty (Firestore needs no schema).

        Seeds use the fixed ids 1..N and ``create()``, so instances starting concurrently cannot
        insert duplicates.
        """
        reports = self.db.collection(REPORTS)
        if any(True for _ in reports.limit(1).stream()):
            return
        now = datetime.now()
        for report_id, seed in enumerate(load_seed_reports(), start=1):
            created = seed_created_at(seed, now)
            data: dict[str, Any] = {
                "id": report_id,
                "city": seed["city"],
                "neighborhood": seed["neighborhood"],
                "report_type": seed["report_type"],
                "severity": seed["severity"],
                "description": seed["description"],
                "author": seed["author"],
                "upvotes": seed["upvotes"],
                "created_at": created.strftime(REPORT_TIME_FORMAT),
                "created_ts": int(created.timestamp() * 1_000_000),
            }
            try:
                reports.document(str(report_id)).create(data)
            except AlreadyExists:
                continue

    # ---- profiles ----------------------------------------------------------------------------

    def get_profile(self, client_id: str) -> HouseholdProfile:
        """Stored profile for a client layered over the defaults (defaults alone if none is stored)."""
        snap = self.db.collection(PROFILES).document(client_id).get()
        data = (snap.to_dict() or {}) if snap.exists else {}
        data.pop("updated_at", None)
        # Documents are only ever written by save_profile with validated fields.
        return resolve_profile(cast(HouseholdProfile, data))

    def save_profile(self, client_id: str, profile: HouseholdProfile) -> HouseholdProfile:
        """Merge validated profile fields into the stored profile (whole-document upsert)."""
        merged: HouseholdProfile = {**self.get_profile(client_id), **profile}
        self.db.collection(PROFILES).document(client_id).set({**merged, "updated_at": datetime.now().isoformat()})
        return merged

    # ---- tracker -----------------------------------------------------------------------------

    def get_tracker_state(self, client_id: str, today: date | None = None) -> TrackerState:
        """Totals, today's completed action ids, current streak and the 12 most recent logs for a client."""
        today = today or date.today()
        today_iso = today.isoformat()
        query = self.db.collection(ACTIONS).where(filter=firestore.FieldFilter("client_id", "==", client_id))
        logs = [_to_log(snap.to_dict() or {}) for snap in query.stream()]
        logs.sort(key=lambda log: log["id"], reverse=True)
        return {
            "today_completed_ids": [log["action_id"] for log in logs if log["completed_date"] == today_iso],
            "total_actions_completed": len(logs),
            "total_co2_saved_kg": round(sum(log["co2_saved_kg"] for log in logs), 1),
            "total_pm25_avoided_ugm3": round(sum(log["pm25_saved_ugm3"] for log in logs), 1),
            "streak_days": compute_streak({log["completed_date"] for log in logs}, today),
            "recent_logs": logs[:RECENT_LOG_LIMIT],
        }

    def log_completed_action(self, client_id: str, action: TrackerAction, today: date | None = None) -> TrackerState:
        """Toggle a validated action for today: create its document, or delete it if it already exists."""
        today = today or date.today()
        today_iso = today.isoformat()
        ref = self.db.collection(ACTIONS).document(action_doc_id(client_id, action["action_id"], today_iso))
        try:
            ref.create(
                {
                    "client_id": client_id,
                    "action_id": action["action_id"],
                    "title": action["title"],
                    "category": action["category"],
                    "city": action["city"],
                    "pm25_saved_ugm3": action["pm25_saved_ugm3"],
                    "co2_saved_kg": action["co2_saved_kg"],
                    "completed_date": today_iso,
                    "created_at": datetime.now().strftime("%H:%M"),
                    "seq": self._clock_us(),
                }
            )
        except AlreadyExists:
            ref.delete()
        return self.get_tracker_state(client_id, today)

    # ---- community reports -------------------------------------------------------------------

    def list_community_reports(self, city: str | None = None) -> list[CommunityReport]:
        """Latest 40 reports (newest first), with the requested city's reports moved to the front."""
        query = self.db.collection(REPORTS).order_by("created_ts", direction=firestore.Query.DESCENDING).limit(REPORT_LIST_LIMIT)
        return city_first([_to_report(snap.to_dict() or {}) for snap in query.stream()], city)

    def add_community_report(self, report: ReportInput) -> list[CommunityReport]:
        """Store a validated report under a fresh safe-integer id and return the list ranked for its city."""
        now_us = self._clock_us()
        data: dict[str, Any] = {
            **report,
            "upvotes": 1,
            "created_at": datetime.now().strftime(REPORT_TIME_FORMAT),
            "created_ts": now_us,
        }
        reports = self.db.collection(REPORTS)
        for report_id in range(now_us, now_us + ID_ATTEMPTS):
            if report_id > MAX_SAFE_INTEGER:  # unreachable from the real clock before the year 2255
                break
            try:
                reports.document(str(report_id)).create({**data, "id": report_id})
            except AlreadyExists:
                continue
            return self.list_community_reports(report["city"])
        raise RuntimeError("Could not allocate a unique community report id.")

    def upvote_community_report(self, client_id: str, report_id: int, city: str | None = None) -> list[CommunityReport]:
        """Each client may upvote a given report at most once; unknown report ids are ignored."""
        report_ref = self.db.collection(REPORTS).document(str(report_id))
        if report_ref.get().exists:
            vote_ref = self.db.collection(REPORT_VOTES).document(vote_doc_id(report_id, client_id))
            try:
                vote_ref.create({"report_id": report_id, "client_id": client_id, "created_at": datetime.now().isoformat()})
            except AlreadyExists:
                pass
            else:
                report_ref.update({"upvotes": firestore.Increment(1)})
        return self.list_community_reports(city)
