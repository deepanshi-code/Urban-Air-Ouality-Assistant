"""
Tailored Recommendations & Direct Choice Impact Engine.

Generates personalized guidance across the three core pillars:
1. Low-Emission Daily Routines
2. Indoor Air Quality Hacks
3. Sustainable Alternatives

Every recommendation includes transparent, quantitative impact metrics
(PM2.5 lung-dose avoided, CO2e saved, household cost impact, and scientific why).
"""

from __future__ import annotations

from typing import Any

from backend.ai.ml_model import ml_engine

DEFAULT_PROFILE: dict[str, Any] = {
    "household_name": "Sharma Family",
    "household_size": 4,
    "has_children": True,
    "has_elderly": False,
    "has_asthma": True,
    "commute_mode": "car",  # car | metro | bike_walk | wfh
    "cooking_fuel": "gas",  # gas | induction | electric_hood | biomass
    "has_purifier": False,
    "home_type": "apartment",  # apartment | house
    "budget_tier": "moderate",  # low | moderate | flexible
}


def build_recommendations(air_data: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    """Generate ranked, personalized suggestions with quantified direct impact."""
    p = {**DEFAULT_PROFILE, **profile}
    aqi = air_data["current"]["us_aqi"]
    pm25 = air_data["current"]["pm25"]
    no2 = air_data["current"]["no2"]
    city_name = air_data["location"]["name"]
    safe_win = air_data["ml_forecast"]["safe_ventilation_window"]
    peak = air_data["ml_forecast"]["peak_smog"]
    inv_level = air_data["ml_forecast"]["inversion_level"]

    sensitive_group = p["has_children"] or p["has_elderly"] or p["has_asthma"]
    severe_smog = aqi >= 151

    catalog: list[dict[str, Any]] = [
        {
            "id": "indoor-purifier-or-crbox",
            "category": "Indoor Air Quality Hack",
            "title": (
                "Run HEPA Purifier on High in Bedroom & Living Zone"
                if p["has_purifier"]
                else "Build a $45 DIY Corsi-Rosenthal MERV-13 Air Filter"
            ),
            "short_label": "Use an air purifier" if p["has_purifier"] else "DIY MERV-13 box filter",
            "priority_score": 98 if (severe_smog or sensitive_group) else 76,
            "effort": "15 mins setup" if not p["has_purifier"] else "1 tap",
            "pm25_drop_ugm3": round(pm25 * 0.52, 1),
            "lung_dose_drop_pct": 48,
            "co2_saved_kg_week": 0.4,
            "monthly_savings_usd": 0 if p["has_purifier"] else 14,
            "why_it_works": (
                f"In {city_name}, outdoor PM2.5 ({pm25} µg/m³) seeps indoors through window gaps. "
                f"A true HEPA or 4-filter MERV-13 box fan delivers ~220–360 m³/h CADR, cutting indoor fine particles by ~50% within 45 minutes."
            ),
            "direct_impact_summary": (
                f"Cuts indoor PM2.5 by ~{round(pm25 * 0.52, 1)} µg/m³ — shielding "
                f"{'asthma-sensitive airways' if p['has_asthma'] else 'your family'} from {round(pm25 * 0.52 / 22.0, 1)} cigarette-equivalents/day."
            ),
            "steps": [
                "Place the unit in the bedroom 2 hours before sleep with doors closed.",
                "Keep fan speed on Medium-High during tonight's peak at " + peak["time_label"] + ".",
                "Avoid placing directly behind curtains or corners so airflow circulates freely.",
            ],
        },
        {
            "id": "routine-smart-ventilation",
            "category": "Low-Emission Daily Routine",
            "title": f"Ventilate Strictly During Clean Window ({safe_win['start_label']}–{safe_win['end_label']})",
            "short_label": f"Air out home {safe_win['start_label']}–{safe_win['end_label']}",
            "priority_score": 95 if inv_level in ("High", "Moderate") else 74,
            "effort": "Zero cost",
            "pm25_drop_ugm3": round(max(4.0, (peak["pm25"] - safe_win["avg_pm25"]) * 0.45), 1),
            "lung_dose_drop_pct": 24,
            "co2_saved_kg_week": 1.2,
            "monthly_savings_usd": 8,
            "why_it_works": (
                f"Winter thermal inversions trap smog overnight and lift briefly mid-afternoon. "
                f"Our ML model predicts outdoor PM2.5 dips to {safe_win['avg_pm25']} µg/m³ (AQI {safe_win['avg_aqi']}) between "
                f"{safe_win['start_label']} and {safe_win['end_label']}, versus {peak['pm25']} µg/m³ at {peak['time_label']}."
            ),
            "direct_impact_summary": (
                f"Flushes trapped indoor CO₂ and cooking fumes while avoiding {round(max(4.0, peak['pm25'] - safe_win['avg_pm25']), 1)} µg/m³ of peak smog inflow."
            ),
            "steps": [
                f"Cross-open opposite windows for 20 minutes at {safe_win['start_label']}.",
                f"Latch windows and place rolled damp towels on leaky sills before {peak['time_label']}.",
                "Run ceiling fans on low to mix fresh air quickly without over-cooling rooms.",
            ],
        },
        {
            "id": "alt-induction-cooking",
            "category": "Sustainable Alternative",
            "title": (
                "Swap Gas Stove Peak Meals for Induction / Electric Kettle & Hood"
                if p["cooking_fuel"] in ("gas", "biomass")
                else "Keep Using Clean Electric Cooking + Exhaust Hood Discipline"
            ),
            "short_label": "Clean electric cooking swap",
            "priority_score": 93 if p["cooking_fuel"] in ("gas", "biomass") else 62,
            "effort": "Daily habit",
            "pm25_drop_ugm3": round(18.5 if p["cooking_fuel"] in ("gas", "biomass") else 6.0, 1),
            "lung_dose_drop_pct": 29 if p["cooking_fuel"] in ("gas", "biomass") else 10,
            "co2_saved_kg_week": 6.8 if p["cooking_fuel"] in ("gas", "biomass") else 1.5,
            "monthly_savings_usd": 12,
            "why_it_works": (
                f"Gas burners emit spikes of NO₂ (currently {no2} µg/m³ outdoors) and ultrafine PM2.5 directly into your kitchen—often "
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
        },
        {
            "id": "alt-metro-trip-chain",
            "category": "Sustainable Alternative",
            "title": (
                f"Shift {p['household_size']}-Person Commutes to Metro / School Carpool + Trip Chaining"
                if p["commute_mode"] == "car"
                else "Maintain Zero-Tailpipe Commute + Off-Peak Errands"
            ),
            "short_label": "Metro / carpool commute",
            "priority_score": 91 if p["commute_mode"] == "car" else 68,
            "effort": "15 mins planning",
            "pm25_drop_ugm3": round(pm25 * 0.14, 1),
            "lung_dose_drop_pct": 16,
            "co2_saved_kg_week": 24.5 if p["commute_mode"] == "car" else 5.0,
            "monthly_savings_usd": 65 if p["commute_mode"] == "car" else 15,
            "why_it_works": (
                "Cold-start car engines in winter emit 3–5× more unburned hydrocarbons and NOₓ in the first 3 km before catalytic converters warm up. "
                "Replacing 3 solo car trips/week with metro or a 3-family school carpool directly removes neighborhood tailpipe plumes."
            ),
            "direct_impact_summary": (
                "Avoids ~24.5 kg CO₂e/week (equivalent to planting 1.1 trees weekly) and trims street-level NO₂ along school zones."
            ),
            "steps": [
                "Combine grocery, pharmacy, and school pickups into one warm-engine loop.",
                "Set car AC to 'Recirculate' in bumper-to-bumper traffic to block cabin PM2.5 by 60%.",
                "Coordinate a rotating 3-family school carpool or rail pass twice a week.",
            ],
        },
        {
            "id": "indoor-wet-mop-zero-smoke",
            "category": "Indoor Air Quality Hack",
            "title": "Damp Microfiber Mopping + Zero Indoor Combustion Rule",
            "short_label": "Wet mop & zero indoor smoke",
            "priority_score": 88 if severe_smog else 72,
            "effort": "10 mins/day",
            "pm25_drop_ugm3": 11.4,
            "lung_dose_drop_pct": 18,
            "co2_saved_kg_week": 0.9,
            "monthly_savings_usd": 9,
            "why_it_works": (
                "Dry brooms and un-HEPA'd vacuums re-suspend settled PM2.5 and heavy metals back to breathing height for hours. "
                "Meanwhile, a single incense stick or paraffin candle can spike indoor PM2.5 above 150 µg/m³ in 20 minutes."
            ),
            "direct_impact_summary": (
                "Prevents ~11.4 µg/m³ of resuspended dust and avoids sudden 100+ µg/m³ indoor smoke bursts."
            ),
            "steps": [
                "Swap dry sweeping for damp microfiber mopping every evening.",
                "Replace candles, mosquito coils, and incense with essential-oil ultrasonic diffusers or LED lamps.",
                "Leave outdoor shoes on an entryway mat to stop tracking tire-wear PM10 indoors.",
            ],
        },
        {
            "id": "routine-n95-hydration-timing",
            "category": "Low-Emission Daily Routine",
            "title": (
                "Wear Fitted N95/KN95 Outdoors & Shift Exercise to Afternoon"
                if aqi >= 101
                else "Schedule Outdoor Runs During Cleanest Afternoon Window"
            ),
            "short_label": "Wear an N95 mask outdoors" if aqi >= 101 else "Time outdoor exercise",
            "priority_score": 96 if aqi >= 151 else 70,
            "effort": "Immediate",
            "pm25_drop_ugm3": round(pm25 * 0.28, 1),
            "lung_dose_drop_pct": 34,
            "co2_saved_kg_week": 0.5,
            "monthly_savings_usd": 0,
            "why_it_works": (
                "Brisk walking or jogging increases minute ventilation 4–8×, pulling fine particulates deep into lower airways. "
                "A properly sealed N95/FFP2 respirator captures ≥92% of PM2.5 particles (compared to ~38% for loose surgical/cloth masks)."
            ),
            "direct_impact_summary": (
                f"Blocks >90% of outdoor PM2.5 during commutes—cutting daily respiratory load by ~{round(pm25 * 0.28, 1)} µg/m³."
            ),
            "steps": [
                "Pinch the nose bridge firmly so exhaled air does not fog glasses.",
                f"Avoid outdoor cardio before 10:00 AM or after 18:00 PM when inversion peaks at {peak['aqi']} AQI.",
                "Choose tree-lined inner lanes rather than arterial highways (30–40% lower exposure).",
            ],
        },
        {
            "id": "alt-community-zero-burn",
            "category": "Sustainable Alternative",
            "title": "Compost Winter Leaves & Audit Building Backup Generators",
            "short_label": "Zero-burn neighborhood pledge",
            "priority_score": 84 if severe_smog else 64,
            "effort": "Community action",
            "pm25_drop_ugm3": 9.5,
            "lung_dose_drop_pct": 12,
            "co2_saved_kg_week": 14.0,
            "monthly_savings_usd": 5,
            "why_it_works": (
                "Open burning of dry leaves and cardboard releases concentrated PAHs, dioxins, and black carbon right at ground level where children play. "
                "Cold-mulching leaves in community bins eliminates toxic smoke while creating rich winter soil."
            ),
            "direct_impact_summary": (
                "Prevents ~14 kg CO₂e + black carbon smoke per household group and improves hyperlocal block AQI."
            ),
            "steps": [
                "Bag fallen leaves for municipal composting or shred into planter mulch.",
                "Report active open waste fires in the Community Pulse tab so local volunteers can respond.",
                "Encourage apartment associations to service diesel gensets or shift to solar/battery backup.",
            ],
        },
    ]

    catalog.sort(key=lambda item: item["priority_score"], reverse=True)

    # Calculate combined potential impact if top 4 are adopted
    top_actions = catalog[:4]
    total_co2_week = round(sum(a["co2_saved_kg_week"] for a in top_actions), 1)
    total_monthly_usd = sum(a["monthly_savings_usd"] for a in top_actions)

    return {
        "city": city_name,
        "aqi": aqi,
        "tailored_for": {
            "household_size": p["household_size"],
            "sensitive_care": sensitive_group,
            "commute_mode": p["commute_mode"],
            "cooking_fuel": p["cooking_fuel"],
        },
        "summary_metrics": {
            "potential_co2_saved_kg_week": total_co2_week,
            "potential_monthly_savings_usd": total_monthly_usd,
            "recommended_count": len(catalog),
        },
        "recommendations": catalog,
    }


def run_what_if_simulation(air_data: dict[str, Any], choices: dict[str, Any]) -> dict[str, Any]:
    """Combine ML indoor mass-balance ODE with weekly CO2e & financial savings math."""
    trajectory = air_data["ml_forecast"]["trajectory"]
    cooking_fuel = choices.get("cooking_fuel", "gas")
    purifier_mode = choices.get("purifier_mode", "none")
    window_habit = choices.get("window_habit", "always_open")
    mask_type = choices.get("mask_type", "none")
    commute_mode = choices.get("commute_mode", "car")
    home_type = choices.get("home_type", "apartment")
    outdoor_hours = float(choices.get("outdoor_hours", 2.0))

    iaq_sim = ml_engine.simulate_indoor_mass_balance(
        outdoor_trajectory=trajectory,
        cooking_fuel=cooking_fuel,
        purifier_mode=purifier_mode,
        window_habit=window_habit,
        mask_type=mask_type,
        home_type=home_type,
        outdoor_hours_per_day=outdoor_hours,
    )

    co2_saved = 0.0
    monthly_savings = 0.0
    choice_explanations: list[dict[str, str]] = []

    if cooking_fuel in ("induction", "electric_hood"):
        co2_saved += 6.8 if cooking_fuel == "induction" else 2.2
        monthly_savings += 10
        choice_explanations.append(
            {
                "choice": "Clean Cooking" if cooking_fuel == "induction" else "Range Hood Active",
                "impact": "Cuts kitchen NO₂ & ultrafine PM2.5 bursts by up to 75% during evening meals.",
            }
        )
    if purifier_mode != "none":
        co2_saved += 0.2
        monthly_savings -= 6 if purifier_mode == "hepa_13" else 3  # electricity cost
        choice_explanations.append(
            {
                "choice": "HEPA 13 Purifier" if purifier_mode == "hepa_13" else "DIY MERV-13 Box Filter",
                "impact": f"Removes 220–360 m³/h of fine PM2.5 continuously inside your {home_type}.",
            }
        )
    if window_habit == "smart_window":
        co2_saved += 1.2
        monthly_savings += 8  # reduced heating loss
        choice_explanations.append(
            {
                "choice": "ML Safe-Window Ventilation",
                "impact": "Opens windows only during the afternoon dispersion dip, blocking peak inversion smog.",
            }
        )
    if commute_mode in ("metro", "bike_walk", "wfh"):
        commute_co2 = {"metro": 21.0, "bike_walk": 28.0, "wfh": 31.0}[commute_mode]
        commute_save = {"metro": 55, "bike_walk": 85, "wfh": 95}[commute_mode]
        co2_saved += commute_co2
        monthly_savings += commute_save
        choice_explanations.append(
            {
                "choice": f"Low-Emission Commute ({commute_mode.replace('_', '/')})",
                "impact": f"Eliminates cold-start winter exhaust plumes and saves {commute_co2} kg CO₂e/week.",
            }
        )
    if mask_type != "none":
        choice_explanations.append(
            {
                "choice": "N95 Respirator Outdoors" if mask_type == "n95" else "Surgical Mask Outdoors",
                "impact": "Filters 92% of inhaled outdoor PM2.5 (N95) vs 38% (surgical) during errands.",
            }
        )

    return {
        **iaq_sim,
        "weekly_co2_saved_kg": round(co2_saved, 1),
        "annual_trees_equivalent": round((co2_saved * 52) / 21.0, 1),
        "estimated_monthly_savings_usd": round(monthly_savings, 0),
        "choice_explanations": choice_explanations,
    }
