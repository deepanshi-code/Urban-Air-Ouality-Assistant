"""End-to-end API tests through the ASGI app (network mocked via offline mode)."""

from __future__ import annotations

import math
import uuid

from starlette.testclient import TestClient

DELHI = {"city": "New Delhi"}


def test_health_reports_features(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["status"] == "ok"
    assert body["ml_model_ready"] is True
    assert body["genai"]["enabled"] is False
    assert body["genai"]["model"] == "gemini-2.5-flash"
    assert body["genai"]["models_available"] == []
    assert set(body["genai"]["last_call"]) == {"state", "reason", "model", "checked_at", "error_code", "error_type"}


def test_air_quality_by_city_and_coordinates(client: TestClient) -> None:
    by_city = client.get("/api/air-quality", params={"city": "New Delhi"})
    assert by_city.status_code == 200
    assert by_city.json()["location"]["name"] == "New Delhi"
    by_geo = client.get("/api/air-quality", params={"lat": "51.5", "lon": "-0.12"})
    assert by_geo.status_code == 200
    assert by_geo.json()["location"]["name"] == "London"


def test_air_quality_rejects_invalid_coordinates(client: TestClient) -> None:
    resp = client.get("/api/air-quality", params={"lat": "abc", "lon": "1"})
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "invalid_number"


def test_city_search(client: TestClient) -> None:
    body = client.get("/api/cities/search", params={"q": "seoul"}).json()
    assert body["cities"][0]["name"] == "Seoul"
    assert "New Delhi" in body["presets"]


def test_recommendations_use_server_side_telemetry(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post("/api/recommendations", json={"location": DELHI, "profile": {"commute_mode": "metro"}}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["city"] == "New Delhi"
    assert body["tailored_for"]["commute_mode"] == "metro"
    # A tampered client-side air_data payload is ignored entirely.
    tampered = client.post(
        "/api/recommendations", json={"location": DELHI, "air_data": {"current": {"us_aqi": 1}}}, headers=headers
    )
    assert tampered.json()["aqi"] == body["aqi"]


def test_recommendations_require_client_id(client: TestClient) -> None:
    resp = client.post("/api/recommendations", json={"location": DELHI})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_client_id"


def test_what_if(client: TestClient) -> None:
    resp = client.post(
        "/api/what-if", json={"location": DELHI, "choices": {"purifier_mode": "hepa_13", "window_habit": "smart_window"}}
    )
    assert resp.status_code == 200
    assert resp.json()["lung_dose_reduction_pct"] > 0
    bad = client.post("/api/what-if", json={"location": DELHI, "choices": {"purifier_mode": "unicorn"}})
    assert bad.status_code == 422


def test_chat(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post(
        "/api/chat",
        json={
            "message": "My child has asthma, how do we prep tonight?",
            "location": DELHI,
            "history": [{"role": "user", "content": "hi"}],
        },
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["reply"] and len(body["impact_cards"]) > 0
    empty = client.post("/api/chat", json={"message": "   "}, headers=headers)
    assert empty.status_code == 422


def test_chat_ignores_client_supplied_api_key(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post("/api/chat", json={"message": "hello", "gemini_api_key": "attacker-key"}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["engine"].startswith("Local")


def test_ml_explain(client: TestClient) -> None:
    body = client.get("/api/ml/explain").json()
    assert body["data_source"] == "open-meteo-historical"
    assert 0.0 < body["r2_score"] <= 1.0  # real held-out data; the old > 0.85 bar measured fit to a synthetic formula
    assert "indoor_ode" in body["equations"]
    for value in (body["mae_ugm3"], body["rmse_ugm3"], body["baseline"]["mae_ugm3"], body["skill_vs_persistence"]):
        assert math.isfinite(value)
    # evaluated against persistence on the same held-out samples; the model genuinely beats it overall (skill ~0.26)
    assert body["mae_ugm3"] < body["baseline"]["mae_ugm3"]


def test_profile_round_trip_per_client(client: TestClient, headers: dict[str, str]) -> None:
    saved = client.post("/api/profile", json={"household_name": "Test Home", "household_size": 2}, headers=headers)
    assert saved.status_code == 200 and saved.json()["household_name"] == "Test Home"
    assert client.get("/api/profile", headers=headers).json()["household_size"] == 2
    other = {"X-Client-Id": str(uuid.uuid4())}
    assert client.get("/api/profile", headers=other).json()["household_name"] != "Test Home"
    assert client.post("/api/profile", json={"home_type": "castle"}, headers=headers).status_code == 422


def test_tracker_toggle(client: TestClient, headers: dict[str, str]) -> None:
    action = {
        "action_id": "routine-smart-ventilation",
        "title": "Ventilate",
        "category": "Routine",
        "city": "New Delhi",
        "pm25_saved_ugm3": 12.0,
        "co2_saved_kg": 1.2,
    }
    on = client.post("/api/tracker", json=action, headers=headers).json()
    assert on["today_completed_ids"] == ["routine-smart-ventilation"]
    assert on["streak_days"] == 1
    off = client.post("/api/tracker", json=action, headers=headers).json()
    assert off["today_completed_ids"] == []
    assert client.get("/api/tracker", headers=headers).status_code == 200


def test_community_reports_flow(client: TestClient, headers: dict[str, str]) -> None:
    created = client.post(
        "/api/community/reports",
        json={
            "city": "New Delhi",
            "neighborhood": "Block C",
            "report_type": "Traffic Bottleneck",
            "severity": "High",
            "description": "<script>alert(1)</script> idling buses",
            "author": "QA",
        },
    )
    assert created.status_code == 201
    report = created.json()["reports"][0]
    assert report["neighborhood"] == "Block C"
    # Stored verbatim as text; React escapes on render, and CSP blocks inline scripts.
    assert report["description"].startswith("<script>")

    upvoted = client.post(
        "/api/community/reports", json={"action": "upvote", "report_id": report["id"], "city": "New Delhi"}, headers=headers
    )
    assert next(r for r in upvoted.json()["reports"] if r["id"] == report["id"])["upvotes"] == 2

    listed = client.get("/api/community/reports", params={"city": "New Delhi"}).json()["reports"]
    assert listed[0]["city"] == "New Delhi"

    missing = client.post("/api/community/reports", json={"description": ""})
    assert missing.status_code == 422
    bad_vote = client.post("/api/community/reports", json={"action": "upvote"}, headers=headers)
    assert bad_vote.status_code == 422


def test_chat_language_validation(client: TestClient, headers: dict[str, str]) -> None:
    ok = client.post("/api/chat", json={"message": "hi", "language": "hi"}, headers=headers)
    assert ok.status_code == 200
    assert ok.json()["engine"].startswith("Local")  # local engine stays English
    bad = client.post("/api/chat", json={"message": "hi", "language": "de"}, headers=headers)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_choice"
