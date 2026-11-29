"""
End-to-end smoke test of the core user journey: telemetry → recommendations → what-if → chat.

Detailed unit and API tests live in the other test_*.py modules.
"""

from __future__ import annotations

from starlette.testclient import TestClient


def test_core_user_journey(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get("/api/health").json()["ml_model_ready"] is True

    aq = client.get("/api/air-quality", params={"city": "New Delhi"})
    assert aq.status_code == 200
    data = aq.json()
    assert data["location"]["name"] == "New Delhi"
    assert len(data["pollutants"]) == 6

    location = {"city": "New Delhi", "lat": data["location"]["lat"], "lon": data["location"]["lon"]}
    recs = client.post("/api/recommendations", json={"location": location}, headers=headers)
    assert recs.status_code == 200
    assert len(recs.json()["recommendations"]) >= 6

    sim = client.post(
        "/api/what-if",
        json={
            "location": location,
            "choices": {
                "cooking_fuel": "induction",
                "purifier_mode": "hepa_13",
                "window_habit": "smart_window",
                "mask_type": "n95",
                "commute_mode": "metro",
            },
        },
    )
    assert sim.status_code == 200
    assert sim.json()["lung_dose_reduction_pct"] > 25.0

    chat = client.post(
        "/api/chat",
        json={"message": "My child has asthma, how do we prep tonight?", "location": location},
        headers=headers,
    )
    assert chat.status_code == 200
    assert chat.json()["reply"]
    assert len(chat.json()["impact_cards"]) > 0
