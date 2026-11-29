"""Tests for per-client persistence, streak logic, and community vote integrity."""

from __future__ import annotations

import uuid
from datetime import date

from backend.services import storage


def _cid() -> str:
    return str(uuid.uuid4())


def _action(action_id: str = "mask") -> dict:
    return {
        "action_id": action_id,
        "title": "Wear N95",
        "category": "Routine",
        "city": "Delhi",
        "pm25_saved_ugm3": 10.0,
        "co2_saved_kg": 1.0,
    }


def setup_module() -> None:
    storage.init_db()


def test_profiles_are_isolated_per_client() -> None:
    a, b = _cid(), _cid()
    storage.save_profile(a, {"household_name": "Alpha", "has_asthma": False})
    assert storage.get_profile(a)["household_name"] == "Alpha"
    assert storage.get_profile(b)["household_name"] != "Alpha"


def test_tracker_toggle_and_isolation() -> None:
    a, b = _cid(), _cid()
    state = storage.log_completed_action(a, _action())
    assert state["today_completed_ids"] == ["mask"]
    assert state["total_co2_saved_kg"] == 1.0
    assert storage.get_tracker_state(b)["total_actions_completed"] == 0
    state = storage.log_completed_action(a, _action())  # toggle off
    assert state["today_completed_ids"] == []


def test_streak_counts_only_consecutive_days() -> None:
    today = date(2026, 11, 28)
    assert storage.compute_streak({"2026-11-28", "2026-11-27", "2026-11-26"}, today) == 3
    assert storage.compute_streak({"2026-11-27", "2026-11-26"}, today) == 2  # nothing yet today
    assert storage.compute_streak({"2026-11-28", "2026-11-25"}, today) == 1  # gap breaks streak
    assert storage.compute_streak(set(), today) == 0


def test_tracker_streak_end_to_end() -> None:
    cid = _cid()
    storage.log_completed_action(cid, _action("a"), today=date(2026, 11, 27))
    state = storage.log_completed_action(cid, _action("b"), today=date(2026, 11, 28))
    assert state["streak_days"] == 2
    assert len(state["recent_logs"]) == 2


def test_report_upvote_once_per_client() -> None:
    reports = storage.add_community_report(
        {
            "city": "Testville",
            "neighborhood": "Block A",
            "report_type": "Construction Dust",
            "severity": "Medium",
            "description": "Dusty site",
            "author": "Tester",
        }
    )
    report_id = reports[0]["id"]
    voter = _cid()
    storage.upvote_community_report(voter, report_id, "Testville")
    after = storage.upvote_community_report(voter, report_id, "Testville")
    assert next(r for r in after if r["id"] == report_id)["upvotes"] == 2
    storage.upvote_community_report(_cid(), report_id)
    final = storage.list_community_reports("Testville")
    assert final[0]["id"] == report_id and final[0]["upvotes"] == 3


def test_upvote_unknown_report_is_noop() -> None:
    before = storage.list_community_reports()
    after = storage.upvote_community_report(_cid(), 999_999)
    assert [r["upvotes"] for r in before] == [r["upvotes"] for r in after]
