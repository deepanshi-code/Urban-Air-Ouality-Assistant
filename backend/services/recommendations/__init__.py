"""
Tailored recommendations across the three core pillars.

1. Low-Emission Daily Routines
2. Indoor Air Quality Hacks
3. Sustainable Alternatives

Each recommendation is produced by one small builder registered in `RECOMMENDATION_BUILDERS`
(see `builders`); all builders read from a shared, immutable `RecommendationContext` (see `context`).
"""

from __future__ import annotations

from backend.models import AirQualityData, HouseholdProfile, RecommendationsResult
from backend.services.recommendations.builders import RECOMMENDATION_BUILDERS
from backend.services.recommendations.context import RecommendationContext

__all__ = ["RECOMMENDATION_BUILDERS", "RecommendationContext", "build_recommendations"]


def build_recommendations(air_data: AirQualityData, profile: HouseholdProfile) -> RecommendationsResult:
    """Generate ranked, personalized suggestions with quantified direct impact."""
    ctx = RecommendationContext.from_inputs(air_data, profile)
    catalog = sorted((build(ctx) for build in RECOMMENDATION_BUILDERS), key=lambda r: r["priority_score"], reverse=True)

    # Combined potential impact if the top 4 are adopted.
    top_actions = catalog[:4]
    return {
        "city": ctx.city,
        "aqi": ctx.aqi,
        "tailored_for": {
            "household_size": ctx.profile["household_size"],
            "sensitive_care": ctx.sensitive_group,
            "commute_mode": ctx.profile["commute_mode"],
            "cooking_fuel": ctx.profile["cooking_fuel"],
        },
        "summary_metrics": {
            "potential_co2_saved_kg_week": round(sum(a["co2_saved_kg_week"] for a in top_actions), 1),
            "potential_monthly_savings_usd": sum(a["monthly_savings_usd"] for a in top_actions),
            "recommended_count": len(catalog),
        },
        "recommendations": catalog,
    }
