"""Day planner: slot selection, constraints, overlap handling, tips, dose maths, validation and API."""

from __future__ import annotations

from collections.abc import Sequence

import pytest
from starlette.testclient import TestClient

from backend.ai.ml_model import pm25_to_us_aqi
from backend.errors import ApiError
from backend.models import ForecastPoint, PlanActivityRequest
from backend.services.planner import ACTIVITIES, ACTIVITY_IDS, plan_day
from backend.validation import MAX_PLAN_ACTIVITIES, validate_plan_activities

DELHI = {"city": "New Delhi"}
CLEAN_ADULTS = {"has_children": False, "has_elderly": False, "has_asthma": False}


def trajectory(pm25: Sequence[float], first_hour: int = 0) -> list[ForecastPoint]:
    """Synthetic forecast: one point per value, starting at ``first_hour`` and wrapping at midnight."""
    return [
        {
            "offset_hour": i,
            "hour": (first_hour + i) % 24,
            "time_label": f"{(first_hour + i) % 24:02d}:00",
            "pm25": float(v),
            "aqi": pm25_to_us_aqi(float(v)),
            "wind_kmh": 5.0,
            "humidity_pct": 60.0,
            "is_ventilation_safe": False,
        }
        for i, v in enumerate(pm25)
    ]


def flat(value: float = 100.0) -> list[float]:
    return [value] * 24


def req(activity_id: str, window: tuple[int, int] | None = None) -> PlanActivityRequest:
    return {"id": activity_id, "window": window}


def at_hour(values: list[float], hour: int, value: float, first_hour: int = 0) -> list[float]:
    """Set the value for a clock hour in a trajectory starting at ``first_hour``."""
    out = list(values)
    out[(hour - first_hour) % 24] = value
    return out


# --------------------------------------------------------------------------- slot selection


def test_picks_the_cleanest_hour_and_compares_with_the_worst() -> None:
    pm = at_hour(at_hour(flat(100), 14, 20), 18, 200)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("exercise")])
    item = plan["activities"][0]
    assert item["start"] == "14:00"
    assert item["end"] == "15:00"
    assert item["worst_time"] == "18:00"
    # 20 µg/m³ × 1 h × 0.5 m³/h × 3 (exercise) = 30 µg; worst 200 × 1.5 = 300 µg.
    assert item["dose_ug"] == 30.0
    assert item["worst_dose_ug"] == 300.0
    assert item["dose_saved_pct"] == 90
    assert plan["total_dose_saved_pct"] == 90


def test_partial_hour_dose_maths() -> None:
    pm = at_hour(flat(100), 8, 40)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("school_run"), req("ventilate")])
    school = next(a for a in plan["activities"] if a["id"] == "school_run")
    # 30 min walking: 40 × 0.5 h × 0.5 m³/h × 2 = 20 µg.
    assert (school["start"], school["end"], school["duration_min"]) == ("08:00", "08:30", 30)
    assert school["dose_ug"] == 20.0
    vent = next(a for a in plan["activities"] if a["id"] == "ventilate")
    # 20 min at rest; 08:00 is taken by the school run, so it takes the next-cheapest hour (100 µg/m³).
    assert vent["dose_ug"] == pytest.approx(100 * 20 / 60 * 0.5, abs=0.05)
    assert vent["end"].endswith(":20")


def test_ties_break_to_the_earliest_hour() -> None:
    plan = plan_day(trajectory(flat(50)), CLEAN_ADULTS, [req("errands")])
    item = plan["activities"][0]
    assert item["start"] == "09:00"
    assert item["worst_time"] == "09:00"
    assert item["dose_saved_pct"] == 0


# --------------------------------------------------------------------------- window constraints


def test_default_window_is_respected_even_when_cleaner_air_lies_outside_it() -> None:
    pm = at_hour(at_hour(flat(150), 3, 5), 9, 60)  # 03:00 is cleanest but outside 07:00–09:30
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("school_run")])
    assert plan["activities"][0]["start"] == "09:00"


def test_preferred_window_overrides_the_default() -> None:
    pm = at_hour(at_hour(flat(150), 6, 10), 19, 40)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("exercise", (18, 21))])
    assert plan["activities"][0]["start"] == "19:00"


def test_window_end_is_exclusive_for_the_whole_activity() -> None:
    # Cooking (1 h) in 17–21 may start at 20:00 at the latest; 21:00 is never chosen.
    pm = at_hour(flat(150), 21, 5)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("cooking")])
    assert plan["activities"][0]["start"] == "17:00"


def test_window_wrapping_past_midnight_and_tomorrow_label() -> None:
    first = 20  # forecast runs 20:00 today → 19:00 tomorrow
    pm = at_hour(at_hour(flat(120), 1, 15, first), 23, 30, first)
    plan = plan_day(trajectory(pm, first), CLEAN_ADULTS, [req("ventilate", (22, 3))])
    item = plan["activities"][0]
    assert (item["start"], item["day"]) == ("01:00", "tomorrow")
    plan2 = plan_day(trajectory(at_hour(flat(120), 23, 5, first), first), CLEAN_ADULTS, [req("ventilate", (22, 3))])
    assert (plan2["activities"][0]["start"], plan2["activities"][0]["day"]) == ("23:00", "today")


def test_activity_ending_at_midnight_formats_wrapped_end_time() -> None:
    pm = at_hour(flat(100), 23, 10)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("exercise", (22, 24))])
    assert (plan["activities"][0]["start"], plan["activities"][0]["end"]) == ("23:00", "00:00")


# --------------------------------------------------------------------------- overlaps


def test_overlap_is_avoided_greedily_by_impact() -> None:
    # Errands and exercise both prefer 13:00. Exercise (×3) has more to gain, so it keeps 13:00
    # and errands take the next cleanest free hour.
    pm = at_hour(at_hour(flat(200), 13, 20), 15, 40)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("errands"), req("exercise")])
    by_id = {a["id"]: a for a in plan["activities"]}
    assert by_id["exercise"]["start"] == "13:00"
    assert by_id["errands"]["start"] == "15:00"
    assert not by_id["errands"]["overlaps"]
    # Output is chronological.
    assert [a["id"] for a in plan["activities"]] == ["exercise", "errands"]
    timeline = {t["hour"]: t["activity_ids"] for t in plan["timeline"]}
    assert timeline[13] == ["exercise"]
    assert timeline[15] == ["errands"]
    assert timeline[14] == []


def test_unavoidable_overlap_is_flagged() -> None:
    pm = at_hour(flat(100), 7, 10)
    plan = plan_day(trajectory(pm), CLEAN_ADULTS, [req("school_run", (7, 8)), req("exercise", (7, 8))])
    assert all(a["start"] == "07:00" for a in plan["activities"])
    assert sorted(a["overlaps"] for a in plan["activities"]) == [False, True]
    assert sorted(next(t for t in plan["timeline"] if t["hour"] == 7)["activity_ids"]) == ["exercise", "school_run"]


# --------------------------------------------------------------------------- tips & sensitive households


def test_n95_tip_only_when_even_the_best_hour_is_unhealthy() -> None:
    dirty = plan_day(trajectory(flat(80)), CLEAN_ADULTS, [req("errands")])  # AQI ~163
    assert "N95" in dirty["activities"][0]["tip"]
    clean = plan_day(trajectory(flat(5)), CLEAN_ADULTS, [req("errands")])
    assert clean["activities"][0]["tip"] == "Relatively clean air at this time — no mask needed."


def test_sensitive_households_get_stricter_thresholds() -> None:
    usg = trajectory(flat(45))  # AQI ~125: Unhealthy for Sensitive Groups
    adults = plan_day(usg, CLEAN_ADULTS, [req("errands"), req("exercise"), req("ventilate")])
    kids = plan_day(usg, {"has_children": True}, [req("errands"), req("exercise"), req("ventilate")])
    assert adults["sensitive_household"] is False
    assert kids["sensitive_household"] is True
    adult_tips = {a["id"]: a["tip"] for a in adults["activities"]}
    kid_tips = {a["id"]: a["tip"] for a in kids["activities"]}
    assert "N95 is advised" not in adult_tips["errands"]
    assert "especially children" in kid_tips["errands"]
    assert "Keep the intensity moderate" in adult_tips["exercise"]
    assert "move the workout indoors" in kid_tips["exercise"]
    assert "keep windows shut" in adult_tips["ventilate"]
    assert any("sensitive household" in a["value"] for a in kids["assumptions"])
    assert not any("sensitive household" in a["value"] for a in adults["assumptions"])


def test_ventilation_tips() -> None:
    clean = plan_day(trajectory(at_hour(flat(8), 20, 60)), CLEAN_ADULTS, [req("ventilate")])
    assert "Open windows wide" in clean["activities"][0]["tip"]
    assert "20:00 smog peak" in clean["activities"][0]["tip"]
    dirty = plan_day(trajectory(flat(100)), {"has_purifier": True}, [req("ventilate")])
    assert "run your purifier" in dirty["activities"][0]["tip"]
    dirty_no_purifier = plan_day(trajectory(flat(100)), {"has_purifier": False}, [req("ventilate")])
    assert "MERV-13" in dirty_no_purifier["activities"][0]["tip"]


def test_cooking_tip_warns_about_the_peak_inside_its_window() -> None:
    peak_in_window = plan_day(trajectory(at_hour(flat(8), 19, 300)), CLEAN_ADULTS, [req("cooking")])
    tip = peak_in_window["activities"][0]["tip"]
    assert tip.startswith("Use the hood or induction")
    assert "Smog peaks at 19:00" in tip
    assert "vent through the hood" not in tip
    peak_outside = plan_day(trajectory(at_hour(flat(100), 8, 300)), CLEAN_ADULTS, [req("cooking")])
    tip2 = peak_outside["activities"][0]["tip"]
    assert "Smog peaks" not in tip2
    assert "vent through the hood" in tip2


def test_moderate_air_walking_tip() -> None:
    plan = plan_day(trajectory(flat(30)), CLEAN_ADULTS, [req("errands")])  # AQI ~ 90 (Moderate)
    assert plan["activities"][0]["tip"] == "Relatively clean air at this time — no mask needed."
    plan_usg = plan_day(trajectory(flat(45)), CLEAN_ADULTS, [req("errands")])
    assert plan_usg["activities"][0]["tip"].startswith("Prefer side streets")


# --------------------------------------------------------------------------- output shape


def test_every_output_field_is_present() -> None:
    plan = plan_day(trajectory(flat(60), 15), {}, [req(i) for i in ACTIVITY_IDS], city="Testville", data_source="unit")
    assert set(plan) == {
        "city",
        "data_source",
        "sensitive_household",
        "activities",
        "total_dose_ug",
        "total_worst_dose_ug",
        "total_dose_saved_pct",
        "timeline",
        "assumptions",
    }
    assert (plan["city"], plan["data_source"]) == ("Testville", "unit")
    assert len(plan["activities"]) == len(ACTIVITY_IDS)
    for item in plan["activities"]:
        assert set(item) == {
            "id",
            "label",
            "start",
            "end",
            "day",
            "duration_min",
            "forecast_aqi",
            "forecast_pm25",
            "aqi_category",
            "dose_ug",
            "worst_time",
            "worst_dose_ug",
            "dose_saved_pct",
            "overlaps",
            "tip",
        }
        assert item["label"] == ACTIVITIES[item["id"]].label
        assert 0 <= item["dose_saved_pct"] <= 100
    assert len(plan["timeline"]) == 24
    assert set(plan["timeline"][0]) == {"hour", "time_label", "aqi", "aqi_category", "activity_ids"}
    assert {a["status"] for a in plan["assumptions"]} <= {"Sourced", "Modelled", "Assumption"}
    assert plan["total_dose_ug"] == pytest.approx(sum(a["dose_ug"] for a in plan["activities"]), abs=0.2)


def test_empty_activity_list_returns_an_empty_plan() -> None:
    plan = plan_day(trajectory(flat(0)), {}, [])
    assert plan["activities"] == []
    assert plan["total_dose_saved_pct"] == 0
    assert all(t["activity_ids"] == [] for t in plan["timeline"])


# --------------------------------------------------------------------------- validation


def test_validation_defaults_and_disabled_items() -> None:
    assert [a["id"] for a in validate_plan_activities(None)] == list(ACTIVITY_IDS)
    out = validate_plan_activities(
        [{"id": "exercise", "window": [18, 21]}, {"id": "cooking", "enabled": False}, {"id": "ventilate", "window": [22, 2]}]
    )
    assert out == [{"id": "exercise", "window": (18, 21)}, {"id": "ventilate", "window": (22, 2)}]
    assert validate_plan_activities([{"id": "errands", "window": [0, 24]}]) == [{"id": "errands", "window": (0, 24)}]
    assert validate_plan_activities([{"id": "errands", "window": [24, 6]}]) == [{"id": "errands", "window": (24, 6)}]


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("exercise", "invalid_field"),
        ([{"id": "exercise"}] * (MAX_PLAN_ACTIVITIES + 1), "too_many_activities"),
        (["exercise"], "invalid_field"),
        ([{}], "missing_field"),
        ([{"id": "skydiving"}], "invalid_choice"),
        ([{"id": "exercise"}, {"id": "exercise", "enabled": False}], "duplicate_activity"),
        ([{"id": "exercise", "enabled": "yes"}], "invalid_field"),
        ([{"id": "exercise", "window": "morning"}], "invalid_window"),
        ([{"id": "exercise", "window": [6]}], "invalid_window"),
        ([{"id": "exercise", "window": [6, 25]}], "out_of_range"),
        ([{"id": "exercise", "window": [-1, 6]}], "out_of_range"),
        ([{"id": "exercise", "window": [6.5, 9]}], "invalid_window"),
        ([{"id": "exercise", "window": [True, 9]}], "invalid_window"),
        ([{"id": "exercise", "window": [None, 9]}], "invalid_window"),
        ([{"id": "exercise", "window": [8, 8]}], "invalid_window"),
        ([{"id": "exercise", "window": [0, 0]}], "invalid_window"),
    ],
)
def test_validation_errors(raw: object, code: str) -> None:
    with pytest.raises(ApiError) as exc:
        validate_plan_activities(raw)
    assert exc.value.status == 422
    assert exc.value.code == code


# --------------------------------------------------------------------------- API


def test_plan_api_happy_path(client: TestClient, headers: dict[str, str]) -> None:
    resp = client.post(
        "/api/plan",
        json={"location": DELHI, "profile": {"has_asthma": True}, "activities": [{"id": "exercise"}, {"id": "ventilate"}]},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["city"] == "New Delhi"
    assert body["sensitive_household"] is True
    assert {a["id"] for a in body["activities"]} == {"exercise", "ventilate"}
    assert len(body["timeline"]) == 24
    assert sum(len(t["activity_ids"]) for t in body["timeline"]) == 2
    assert all(a["dose_ug"] <= a["worst_dose_ug"] for a in body["activities"])


def test_plan_api_defaults_to_every_activity(client: TestClient, headers: dict[str, str]) -> None:
    body = client.post("/api/plan", json={"location": DELHI}, headers=headers).json()
    assert [a["id"] for a in sorted(body["activities"], key=lambda a: a["id"])] == sorted(ACTIVITY_IDS)


def test_plan_api_rejects_bad_input(client: TestClient, headers: dict[str, str]) -> None:
    bad = client.post("/api/plan", json={"location": DELHI, "activities": [{"id": "skydiving"}]}, headers=headers)
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "invalid_choice"
    window = client.post("/api/plan", json={"activities": [{"id": "exercise", "window": [9, 30]}]}, headers=headers)
    assert window.status_code == 422
    assert window.json()["error"]["code"] == "out_of_range"


def test_plan_api_requires_client_id(client: TestClient) -> None:
    resp = client.post("/api/plan", json={"location": DELHI, "activities": []})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_client_id"
