"""
SQLite persistence for per-client household profiles, habit tracker, and community smog reports.

- Profile and tracker rows are scoped to an anonymous client id (UUID from the browser), so
  households never see each other's health-related profile data.
- All SQL is parameterised (no string interpolation) to prevent SQL injection.
- Functions are synchronous; the API layer runs them in a threadpool so the event loop never blocks.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import cast

from backend.config import get_settings
from backend.models import CommunityReport, HouseholdProfile, ReportInput, TrackerAction, TrackerLog, TrackerState
from backend.services.profiles import resolve_profile


def _db_path() -> Path:
    return get_settings().db_path


@contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    path = _db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=5.0)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS client_profiles (
        client_id TEXT PRIMARY KEY,
        data_json TEXT NOT NULL,
        updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS client_actions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        client_id TEXT NOT NULL,
        action_id TEXT NOT NULL,
        title TEXT NOT NULL,
        category TEXT NOT NULL,
        city TEXT NOT NULL,
        pm25_saved_ugm3 REAL NOT NULL,
        co2_saved_kg REAL NOT NULL,
        completed_date TEXT NOT NULL,
        created_at TEXT NOT NULL,
        UNIQUE (client_id, action_id, completed_date)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_client_actions_client ON client_actions (client_id, completed_date)",
    """
    CREATE TABLE IF NOT EXISTS community_reports (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        city TEXT NOT NULL,
        neighborhood TEXT NOT NULL,
        report_type TEXT NOT NULL,
        severity TEXT NOT NULL,
        description TEXT NOT NULL,
        author TEXT NOT NULL,
        upvotes INTEGER NOT NULL DEFAULT 1,
        created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS report_votes (
        client_id TEXT NOT NULL,
        report_id INTEGER NOT NULL,
        PRIMARY KEY (client_id, report_id)
    )
    """,
)


def init_db() -> None:
    """Create tables and indexes if missing and seed starter community reports into an empty DB."""
    with _connect() as conn:
        for statement in SCHEMA:
            conn.execute(statement)

        # Seed realistic starter community reports if empty
        count = conn.execute("SELECT COUNT(*) as c FROM community_reports").fetchone()["c"]
        if count == 0:
            now = datetime.now()
            seed_reports = [
                (
                    "New Delhi",
                    "Lodhi Gardens Perimeter",
                    "Clean-Air Pocket",
                    "Low",
                    "Dense tree canopy keeping afternoon PM2.5 noticeably fresher for elderly walkers between 13:30 and 16:00.",
                    "Meera K.",
                    14,
                    (now - timedelta(hours=2)).strftime("%Y-%m-%d %H:%M"),
                ),
                (
                    "New Delhi",
                    "Ring Road / Ashram Junction",
                    "Traffic Bottleneck",
                    "High",
                    "Heavy evening diesel idling; keep car vents on Recirculate and use N95 near bus stops.",
                    "Arjun S.",
                    19,
                    (now - timedelta(hours=4)).strftime("%Y-%m-%d %H:%M"),
                ),
                (
                    "New Delhi",
                    "Sector 14 Park Boundary",
                    "Leaf / Waste Burning",
                    "High",
                    "Dry garden leaf pile smoldering near boundary wall — municipal composting team notified.",
                    "Resident RWA",
                    11,
                    (now - timedelta(hours=6)).strftime("%Y-%m-%d %H:%M"),
                ),
                (
                    "London",
                    "Hackney Wick Canal Path",
                    "Clean-Air Pocket",
                    "Low",
                    "Car-free towpath route lowers NO2 exposure dramatically compared to main road commute.",
                    "Liam T.",
                    9,
                    (now - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M"),
                ),
            ]
            conn.executemany(
                """
                INSERT INTO community_reports
                (city, neighborhood, report_type, severity, description, author, upvotes, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                seed_reports,
            )


def get_profile(client_id: str) -> HouseholdProfile:
    """Stored profile for a client layered over the defaults (defaults alone if none is stored)."""
    with _connect() as conn:
        row = conn.execute("SELECT data_json FROM client_profiles WHERE client_id = ?", (client_id,)).fetchone()
    if row:
        # Rows are only ever written by save_profile with validated fields.
        return resolve_profile(cast(HouseholdProfile, json.loads(row["data_json"])))
    return resolve_profile({})


def save_profile(client_id: str, profile: HouseholdProfile) -> HouseholdProfile:
    """Merge validated profile fields into the stored profile (upsert)."""
    merged: HouseholdProfile = {**get_profile(client_id), **profile}
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO client_profiles (client_id, data_json, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(client_id) DO UPDATE SET data_json = excluded.data_json, updated_at = excluded.updated_at
            """,
            (client_id, json.dumps(merged), datetime.now().isoformat()),
        )
    return merged


def compute_streak(active_dates: set[str], today: date) -> int:
    """Consecutive days with at least one action, ending today (or yesterday if none yet today)."""
    day = today if today.isoformat() in active_dates else today - timedelta(days=1)
    streak = 0
    while day.isoformat() in active_dates:
        streak += 1
        day -= timedelta(days=1)
    return streak


def _row_to_log(row: sqlite3.Row) -> TrackerLog:
    return {
        "id": int(row["id"]),
        "action_id": str(row["action_id"]),
        "title": str(row["title"]),
        "category": str(row["category"]),
        "city": str(row["city"]),
        "pm25_saved_ugm3": float(row["pm25_saved_ugm3"]),
        "co2_saved_kg": float(row["co2_saved_kg"]),
        "completed_date": str(row["completed_date"]),
        "created_at": str(row["created_at"]),
    }


def _row_to_report(row: sqlite3.Row) -> CommunityReport:
    return {
        "id": int(row["id"]),
        "city": str(row["city"]),
        "neighborhood": str(row["neighborhood"]),
        "report_type": str(row["report_type"]),
        "severity": str(row["severity"]),
        "description": str(row["description"]),
        "author": str(row["author"]),
        "upvotes": int(row["upvotes"]),
        "created_at": str(row["created_at"]),
    }


def get_tracker_state(client_id: str, today: date | None = None) -> TrackerState:
    """Totals, today's completed action ids, current streak and the 12 most recent logs for a client."""
    today = today or date.today()
    today_iso = today.isoformat()
    with _connect() as conn:
        totals = conn.execute(
            """
            SELECT COUNT(*) AS n, COALESCE(SUM(co2_saved_kg), 0) AS co2, COALESCE(SUM(pm25_saved_ugm3), 0) AS pm
            FROM client_actions WHERE client_id = ?
            """,
            (client_id,),
        ).fetchone()
        dates = {
            r["completed_date"]
            for r in conn.execute(
                "SELECT DISTINCT completed_date FROM client_actions WHERE client_id = ? AND completed_date >= ?",
                (client_id, (today - timedelta(days=400)).isoformat()),
            )
        }
        today_ids = [
            r["action_id"]
            for r in conn.execute(
                "SELECT action_id FROM client_actions WHERE client_id = ? AND completed_date = ?",
                (client_id, today_iso),
            )
        ]
        recent = [
            _row_to_log(r)
            for r in conn.execute(
                """
                SELECT id, action_id, title, category, city, pm25_saved_ugm3, co2_saved_kg, completed_date, created_at
                FROM client_actions WHERE client_id = ? ORDER BY id DESC LIMIT 12
                """,
                (client_id,),
            )
        ]

    return {
        "today_completed_ids": today_ids,
        "total_actions_completed": int(totals["n"]),
        "total_co2_saved_kg": round(float(totals["co2"]), 1),
        "total_pm25_avoided_ugm3": round(float(totals["pm"]), 1),
        "streak_days": compute_streak(dates, today),
        "recent_logs": recent,
    }


def log_completed_action(client_id: str, action: TrackerAction, today: date | None = None) -> TrackerState:
    """Toggle a validated action for today: log it if absent, remove it if already logged."""
    today = today or date.today()
    today_iso = today.isoformat()
    with _connect() as conn:
        removed = conn.execute(
            "DELETE FROM client_actions WHERE client_id = ? AND action_id = ? AND completed_date = ?",
            (client_id, action["action_id"], today_iso),
        ).rowcount
        if not removed:
            conn.execute(
                """
                INSERT INTO client_actions
                (client_id, action_id, title, category, city, pm25_saved_ugm3, co2_saved_kg, completed_date, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    client_id,
                    action["action_id"],
                    action["title"],
                    action["category"],
                    action["city"],
                    action["pm25_saved_ugm3"],
                    action["co2_saved_kg"],
                    today_iso,
                    datetime.now().strftime("%H:%M"),
                ),
            )
    return get_tracker_state(client_id, today)


def list_community_reports(city: str | None = None) -> list[CommunityReport]:
    """Latest 40 reports, with the requested city's reports ranked first."""
    with _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM community_reports ORDER BY (LOWER(city) = LOWER(?)) DESC, id DESC LIMIT 40",
            ((city or "").strip(),),
        ).fetchall()
    return [_row_to_report(r) for r in rows]


def add_community_report(report: ReportInput) -> list[CommunityReport]:
    """Insert a validated report and return the refreshed list ranked for its city."""
    with _connect() as conn:
        conn.execute(
            """
            INSERT INTO community_reports
            (city, neighborhood, report_type, severity, description, author, upvotes, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                report["city"],
                report["neighborhood"],
                report["report_type"],
                report["severity"],
                report["description"],
                report["author"],
                datetime.now().strftime("%Y-%m-%d %H:%M"),
            ),
        )
    return list_community_reports(report["city"])


def upvote_community_report(client_id: str, report_id: int, city: str | None = None) -> list[CommunityReport]:
    """Each client may upvote a given report at most once."""
    with _connect() as conn:
        exists = conn.execute("SELECT 1 FROM community_reports WHERE id = ?", (report_id,)).fetchone()
        if exists:
            inserted = conn.execute(
                "INSERT OR IGNORE INTO report_votes (client_id, report_id) VALUES (?, ?)",
                (client_id, report_id),
            ).rowcount
            if inserted:
                conn.execute("UPDATE community_reports SET upvotes = upvotes + 1 WHERE id = ?", (report_id,))
    return list_community_reports(city)
