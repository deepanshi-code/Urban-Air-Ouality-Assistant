"""
Recommendation builders: one small pure function per recommendation.

Each builder maps a `RecommendationContext` to a single `Recommendation` with transparent,
quantitative impact metrics (PM2.5 drop, CO2e saved, household cost impact, scientific why).
`RECOMMENDATION_BUILDERS` is the ordered registry consumed by `build_recommendations`.
"""

from __future__ import annotations

from backend.models import Recommendation
from backend.services.recommendations.context import (
    CATEGORY_ALTERNATIVE,
    CATEGORY_INDOOR,
    CATEGORY_ROUTINE,
    RecommendationBuilder,
    RecommendationContext,
)

__all__ = ["RECOMMENDATION_BUILDERS"]


def purifier_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Run an existing purifier, or build a DIY Corsi-Rosenthal box filter."""
    drop = round(ctx.pm25 * 0.52, 1)
    return {
        "id": "indoor-purifier-or-crbox",
        "category": CATEGORY_INDOOR,
        "title": (
            "Run HEPA Purifier on High in Bedroom & Living Zone"
            if ctx.has_purifier
            else "Build a $45 DIY Corsi-Rosenthal MERV-13 Air Filter"
        ),
        "short_label": "Use an air purifier" if ctx.has_purifier else "DIY MERV-13 box filter",
        "priority_score": 98 if (ctx.severe_smog or ctx.sensitive_group) else 76,
        "effort": "15 mins setup" if not ctx.has_purifier else "1 tap",
        "pm25_drop_ugm3": drop,
        "lung_dose_drop_pct": 48,
        "co2_saved_kg_week": 0.4,
        "monthly_savings_usd": 0 if ctx.has_purifier else 14,
        "why_it_works": (
            f"In {ctx.city}, outdoor PM2.5 ({ctx.pm25} µg/m³) seeps indoors through window gaps. "
            f"A HEPA purifier or a DIY MERV-13 box-fan filter delivers roughly 200–350 m³/h of clean air (DIY results vary with the fan and filters); our indoor mass-balance model estimates this can roughly halve indoor fine particles."
        ),
        "direct_impact_summary": (
            f"Cuts indoor PM2.5 by ~{drop} µg/m³ — shielding "
            f"{'asthma-sensitive airways' if ctx.profile['has_asthma'] else 'your family'} from {round(ctx.pm25 * 0.52 / 22.0, 1)} cigarette-equivalents/day."
        ),
        "steps": [
            "Place the unit in the bedroom 2 hours before sleep with doors closed.",
            "Keep fan speed on Medium-High during the smog peak at " + ctx.peak["time_label"] + ".",
            "Avoid placing directly behind curtains or corners so airflow circulates freely.",
        ],
    }


def ventilation_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Air the home only during the ML-predicted clean window."""
    win, peak = ctx.safe_window, ctx.peak
    return {
        "id": "routine-smart-ventilation",
        "category": CATEGORY_ROUTINE,
        "title": f"Ventilate Strictly During Clean Window ({win['start_label']}–{win['end_label']})",
        "short_label": f"Air out home {win['start_label']}–{win['end_label']}",
        "priority_score": 95 if ctx.inversion_level in ("High", "Moderate") else 74,
        "effort": "Zero cost",
        "pm25_drop_ugm3": round(max(4.0, (peak["pm25"] - win["avg_pm25"]) * 0.45), 1),
        "lung_dose_drop_pct": 24,
        "co2_saved_kg_week": 1.2,
        "monthly_savings_usd": 8,
        "why_it_works": (
            f"Winter thermal inversions trap smog overnight and lift briefly mid-afternoon. "
            f"Our ML model predicts outdoor PM2.5 dips to {win['avg_pm25']} µg/m³ (AQI {win['avg_aqi']}) between "
            f"{win['start_label']} and {win['end_label']}, versus {peak['pm25']} µg/m³ at {peak['time_label']}."
        ),
        "direct_impact_summary": (
            f"Flushes trapped indoor CO₂ and cooking fumes while avoiding {round(max(4.0, peak['pm25'] - win['avg_pm25']), 1)} µg/m³ of peak smog inflow."
        ),
        "steps": [
            f"Cross-open opposite windows for 20 minutes at {win['start_label']}.",
            f"Latch windows and place rolled damp towels on leaky sills before {peak['time_label']}.",
            "Run ceiling fans on low to mix fresh air quickly without over-cooling rooms.",
        ],
    }


def cooking_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Swap combustion cooking for induction/electric (or keep clean-cooking discipline)."""
    dirty = ctx.combustion_cooking
    return {
        "id": "alt-induction-cooking",
        "category": CATEGORY_ALTERNATIVE,
        "title": (
            "Swap Gas Stove Peak Meals for Induction / Electric Kettle & Hood"
            if dirty
            else "Keep Using Clean Electric Cooking + Exhaust Hood Discipline"
        ),
        "short_label": "Clean electric cooking swap",
        "priority_score": 93 if dirty else 62,
        "effort": "Daily habit",
        "pm25_drop_ugm3": 18.5 if dirty else 6.0,
        "lung_dose_drop_pct": 29 if dirty else 10,
        "co2_saved_kg_week": 6.8 if dirty else 1.5,
        "monthly_savings_usd": 12,
        "why_it_works": (
            f"Gas burners emit spikes of NO₂ (currently {ctx.no2} µg/m³ outdoors) and ultrafine PM2.5 directly into your kitchen—often "
            f"exceeding outdoor smog levels 3× during evening dinner prep when inversion keeps windows closed."
        ),
        "direct_impact_summary": (
            "Eliminates up to 75% of indoor NO₂ spikes and saves ~6.8 kg CO₂e/week while protecting children's lungs."
        ),
        "steps": [
            "Use an induction cooktop, electric rice cooker, or air-fryer for weekday dinners.",
            "Always switch on your range hood 5 minutes before cooking and leave it on 10 minutes after.",
            "Cover pots with lids to cut steam aerosols and boil time by 35%.",
        ],
    }


def commute_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Shift car trips to metro/carpool with trip chaining."""
    return {
        "id": "alt-metro-trip-chain",
        "category": CATEGORY_ALTERNATIVE,
        "title": (
            f"Shift {ctx.profile['household_size']}-Person Commutes to Metro / School Carpool + Trip Chaining"
            if ctx.drives
            else "Maintain Zero-Tailpipe Commute + Off-Peak Errands"
        ),
        "short_label": "Metro / carpool commute",
        "priority_score": 91 if ctx.drives else 68,
        "effort": "15 mins planning",
        "pm25_drop_ugm3": round(ctx.pm25 * 0.14, 1),
        "lung_dose_drop_pct": 16,
        "co2_saved_kg_week": 24.5 if ctx.drives else 5.0,
        "monthly_savings_usd": 65 if ctx.drives else 15,
        "why_it_works": (
            "Cold-start car engines in winter emit 3–5× more unburned hydrocarbons and NOₓ in the first 3 km before catalytic converters warm up. "
            "Replacing 3 solo car trips/week with metro or a 3-family school carpool directly removes neighborhood tailpipe plumes."
        ),
        "direct_impact_summary": (
            "Avoids an estimated ~24.5 kg CO₂e/week (assumes about 120 km of petrol-car driving replaced) — roughly what one mature tree absorbs in a whole year — and trims street-level NO₂ along school zones."
        ),
        "steps": [
            "Combine grocery, pharmacy, and school pickups into one warm-engine loop.",
            "Set car AC to 'Recirculate' in bumper-to-bumper traffic to block cabin PM2.5 by 60%.",
            "Coordinate a rotating 3-family school carpool or rail pass twice a week.",
        ],
    }


def cleaning_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Damp mopping plus a zero-indoor-combustion rule."""
    return {
        "id": "indoor-wet-mop-zero-smoke",
        "category": CATEGORY_INDOOR,
        "title": "Damp Microfiber Mopping + Zero Indoor Combustion Rule",
        "short_label": "Wet mop & zero indoor smoke",
        "priority_score": 88 if ctx.severe_smog else 72,
        "effort": "10 mins/day",
        "pm25_drop_ugm3": 11.4,
        "lung_dose_drop_pct": 18,
        "co2_saved_kg_week": 0.9,
        "monthly_savings_usd": 9,
        "why_it_works": (
            "Dry brooms and un-HEPA'd vacuums re-suspend settled PM2.5 and heavy metals back to breathing height for hours. "
            "Meanwhile, a single incense stick or paraffin candle can spike indoor PM2.5 above 150 µg/m³ in 20 minutes."
        ),
        "direct_impact_summary": "Prevents ~11.4 µg/m³ of resuspended dust and avoids sudden 100+ µg/m³ indoor smoke bursts.",
        "steps": [
            "Swap dry sweeping for damp microfiber mopping every evening.",
            "Replace candles, mosquito coils, and incense with essential-oil ultrasonic diffusers or LED lamps.",
            "Leave outdoor shoes on an entryway mat to stop tracking tire-wear PM10 indoors.",
        ],
    }


def mask_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Wear a fitted respirator outdoors and time exercise around the clean window."""
    unhealthy = ctx.aqi >= 101
    drop = round(ctx.pm25 * 0.28, 1)
    return {
        "id": "routine-n95-hydration-timing",
        "category": CATEGORY_ROUTINE,
        "title": (
            "Wear Fitted N95/KN95 Outdoors & Shift Exercise to Afternoon"
            if unhealthy
            else "Schedule Outdoor Runs During Cleanest Afternoon Window"
        ),
        "short_label": "Wear an N95 mask outdoors" if unhealthy else "Time outdoor exercise",
        "priority_score": 96 if ctx.severe_smog else 70,
        "effort": "Immediate",
        "pm25_drop_ugm3": drop,
        "lung_dose_drop_pct": 34,
        "co2_saved_kg_week": 0.5,
        "monthly_savings_usd": 0,
        "why_it_works": (
            "Brisk walking or jogging increases minute ventilation 4–8×, pulling fine particulates deep into lower airways. "
            "A NIOSH-certified N95 (or FFP2) filters at least 95% of airborne particles when it seals well to the face; loose surgical or cloth masks leak far more around the edges."
        ),
        "direct_impact_summary": f"A well-fitted N95 blocks most outdoor PM2.5 during commutes—cutting daily respiratory load by an estimated ~{drop} µg/m³.",
        "steps": [
            "Pinch the nose bridge firmly so exhaled air does not fog glasses.",
            f"Avoid outdoor cardio before 10:00 or after 18:00 when inversion peaks at {ctx.peak['aqi']} AQI.",
            "Choose tree-lined inner lanes rather than arterial highways (30–40% lower exposure).",
        ],
    }


def community_recommendation(ctx: RecommendationContext) -> Recommendation:
    """Neighbourhood zero-burn pledge and generator audit."""
    return {
        "id": "alt-community-zero-burn",
        "category": CATEGORY_ALTERNATIVE,
        "title": "Compost Winter Leaves & Audit Building Backup Generators",
        "short_label": "Zero-burn neighborhood pledge",
        "priority_score": 84 if ctx.severe_smog else 64,
        "effort": "Community action",
        "pm25_drop_ugm3": 9.5,
        "lung_dose_drop_pct": 12,
        "co2_saved_kg_week": 14.0,
        "monthly_savings_usd": 5,
        "why_it_works": (
            "Open burning of dry leaves and cardboard releases concentrated PAHs, dioxins, and black carbon right at ground level where children play. "
            "Cold-mulching leaves in community bins eliminates toxic smoke while creating rich winter soil."
        ),
        "direct_impact_summary": "Prevents ~14 kg CO₂e + black carbon smoke per household group and improves hyperlocal block AQI.",
        "steps": [
            "Bag fallen leaves for municipal composting or shred into planter mulch.",
            "Report active open waste fires in the Community Pulse tab so local volunteers can respond.",
            "Encourage apartment associations to service diesel gensets or shift to solar/battery backup.",
        ],
    }


# Registry order is the tie-break order for equal priority scores (the sort is stable).
RECOMMENDATION_BUILDERS: tuple[RecommendationBuilder, ...] = (
    purifier_recommendation,
    ventilation_recommendation,
    cooking_recommendation,
    commute_recommendation,
    cleaning_recommendation,
    mask_recommendation,
    community_recommendation,
)
