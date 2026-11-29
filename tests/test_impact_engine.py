"""Tests for personalised recommendations and the what-if choice simulator."""

from __future__ import annotations

from backend.services.impact_engine import DEFAULT_PROFILE, build_recommendations, run_what_if_simulation


async def test_recommendations_are_ranked_and_complete(delhi) -> None:
    result = build_recommendations(delhi, DEFAULT_PROFILE)
    recs = result["recommendations"]
    assert len(recs) >= 6
    scores = [r["priority_score"] for r in recs]
    assert scores == sorted(scores, reverse=True)
    categories = {r["category"] for r in recs}
    assert categories == {"Low-Emission Daily Routine", "Indoor Air Quality Hack", "Sustainable Alternative"}
    for r in recs:
        assert r["direct_impact_summary"] and r["why_it_works"] and len(r["steps"]) >= 3


async def test_recommendations_personalise_to_household(delhi) -> None:
    car_gas = build_recommendations(delhi, {**DEFAULT_PROFILE, "commute_mode": "car", "cooking_fuel": "gas"})
    metro_induction = build_recommendations(delhi, {**DEFAULT_PROFILE, "commute_mode": "metro", "cooking_fuel": "induction"})
    by_id = lambda res: {r["id"]: r for r in res["recommendations"]}  # noqa: E731
    assert (
        by_id(car_gas)["alt-metro-trip-chain"]["priority_score"]
        > by_id(metro_induction)["alt-metro-trip-chain"]["priority_score"]
    )
    assert (
        by_id(car_gas)["alt-induction-cooking"]["co2_saved_kg_week"]
        > by_id(metro_induction)["alt-induction-cooking"]["co2_saved_kg_week"]
    )
    assert (
        car_gas["summary_metrics"]["potential_co2_saved_kg_week"]
        > metro_induction["summary_metrics"]["potential_co2_saved_kg_week"]
    )


async def test_what_if_quantifies_choices(delhi) -> None:
    choices = {
        "cooking_fuel": "induction",
        "purifier_mode": "hepa_13",
        "window_habit": "smart_window",
        "mask_type": "n95",
        "commute_mode": "metro",
        "home_type": "apartment",
        "outdoor_hours": 2.0,
    }
    sim = run_what_if_simulation(delhi, choices)
    assert sim["lung_dose_reduction_pct"] > 25
    assert sim["weekly_co2_saved_kg"] > 20
    assert sim["scenario_cigarette_equiv"] < sim["baseline_cigarette_equiv"]
    assert len(sim["choice_explanations"]) == 5


async def test_what_if_baseline_has_no_savings(delhi) -> None:
    sim = run_what_if_simulation(delhi, {})
    assert sim["weekly_co2_saved_kg"] == 0
    assert sim["choice_explanations"] == []
