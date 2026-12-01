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


REQUIRED_KEYS = {
    "id",
    "category",
    "title",
    "short_label",
    "priority_score",
    "effort",
    "pm25_drop_ugm3",
    "lung_dose_drop_pct",
    "co2_saved_kg_week",
    "monthly_savings_usd",
    "why_it_works",
    "direct_impact_summary",
    "steps",
}


async def test_registry_builders_produce_complete_unique_recommendations(delhi) -> None:
    from backend.services.impact_engine import RECOMMENDATION_BUILDERS, RecommendationContext

    for profile in ({}, {"has_purifier": True, "commute_mode": "wfh", "cooking_fuel": "induction", "has_children": False}):
        ctx = RecommendationContext.from_inputs(delhi, profile)
        recs = [build(ctx) for build in RECOMMENDATION_BUILDERS]
        for rec in recs:
            assert set(rec) == REQUIRED_KEYS, rec["id"]
            assert isinstance(rec["priority_score"], int) and 0 < rec["priority_score"] <= 100
            assert len(rec["steps"]) == 3
        ids = [r["id"] for r in recs]
        assert len(ids) == len(set(ids))


async def test_context_flags(delhi) -> None:
    from backend.services.impact_engine import RecommendationContext

    ctx = RecommendationContext.from_inputs(delhi, {"has_children": False, "has_asthma": False, "cooking_fuel": "biomass"})
    assert ctx.severe_smog and ctx.combustion_cooking and ctx.drives and not ctx.has_purifier
    assert not ctx.sensitive_group
    assert ctx.profile["household_size"] == DEFAULT_PROFILE["household_size"]  # defaults filled in


async def test_low_aqi_lowers_urgency(delhi) -> None:
    import copy

    clean = copy.deepcopy(delhi)
    clean["current"]["us_aqi"] = 40
    by_id = {r["id"]: r for r in build_recommendations(clean, {"has_children": False, "has_asthma": False})["recommendations"]}
    assert by_id["routine-n95-hydration-timing"]["title"].startswith("Schedule Outdoor Runs")
    assert by_id["indoor-purifier-or-crbox"]["priority_score"] == 76
