"""
What-if simulator: indoor exposure plus weekly CO2e and household savings for a set of choices.

Indoor PM2.5 comes from the ML engine's mass-balance model; the CO2e and cost deltas are simple,
documented per-choice constants (see docs/ASSUMPTIONS.md).
"""

from __future__ import annotations

from backend.ai.ml_model import ml_engine
from backend.models import AirQualityData, ChoiceExplanation, WhatIfChoices, WhatIfResult

__all__ = ["BASELINE_CHOICES", "run_what_if_simulation"]


_COMMUTE_CO2_KG_WEEK = {"metro": 21.0, "bike_walk": 28.0, "wfh": 31.0}
_COMMUTE_SAVINGS_USD = {"metro": 55, "bike_walk": 85, "wfh": 95}


BASELINE_CHOICES: WhatIfChoices = {
    "cooking_fuel": "gas",
    "purifier_mode": "none",
    "window_habit": "always_open",
    "mask_type": "none",
    "commute_mode": "car",
    "home_type": "apartment",
    "outdoor_hours": 2.0,
}


def run_what_if_simulation(air_data: AirQualityData, selected: WhatIfChoices) -> WhatIfResult:
    """Combine ML indoor mass-balance ODE with weekly CO2e & financial savings math."""
    choices: WhatIfChoices = {**BASELINE_CHOICES, **selected}
    cooking_fuel = choices["cooking_fuel"]
    purifier_mode = choices["purifier_mode"]
    window_habit = choices["window_habit"]
    mask_type = choices["mask_type"]
    commute_mode = choices["commute_mode"]
    home_type = choices["home_type"]

    iaq_sim = ml_engine.simulate_indoor_mass_balance(
        outdoor_trajectory=air_data["ml_forecast"]["trajectory"],
        cooking_fuel=cooking_fuel,
        purifier_mode=purifier_mode,
        window_habit=window_habit,
        mask_type=mask_type,
        home_type=home_type,
        outdoor_hours_per_day=float(choices["outdoor_hours"]),
    )

    co2_saved = 0.0
    monthly_savings = 0.0
    explanations: list[ChoiceExplanation] = []

    if cooking_fuel in ("induction", "electric_hood"):
        co2_saved += 6.8 if cooking_fuel == "induction" else 2.2
        monthly_savings += 10
        explanations.append(
            {
                "choice": "Clean Cooking" if cooking_fuel == "induction" else "Range Hood Active",
                "impact": "Cuts kitchen NO₂ & ultrafine PM2.5 bursts by up to 75% during evening meals.",
            }
        )
    if purifier_mode != "none":
        co2_saved += 0.2
        monthly_savings -= 6 if purifier_mode == "hepa_13" else 3  # electricity cost
        explanations.append(
            {
                "choice": "HEPA 13 Purifier" if purifier_mode == "hepa_13" else "DIY MERV-13 Box Filter",
                "impact": f"Continuously filters fine PM2.5 inside your {home_type} (roughly 200–350 m³/h of clean air).",
            }
        )
    if window_habit == "smart_window":
        co2_saved += 1.2
        monthly_savings += 8  # reduced heating loss
        explanations.append(
            {
                "choice": "ML Safe-Window Ventilation",
                "impact": "Opens windows only during the afternoon dispersion dip, blocking peak inversion smog.",
            }
        )
    if commute_mode in _COMMUTE_CO2_KG_WEEK:
        commute_co2 = _COMMUTE_CO2_KG_WEEK[commute_mode]
        co2_saved += commute_co2
        monthly_savings += _COMMUTE_SAVINGS_USD[commute_mode]
        explanations.append(
            {
                "choice": f"Low-Emission Commute ({commute_mode.replace('_', '/')})",
                "impact": f"Eliminates cold-start winter exhaust plumes and saves {commute_co2} kg CO₂e/week.",
            }
        )
    if mask_type != "none":
        explanations.append(
            {
                "choice": "N95 Respirator Outdoors" if mask_type == "n95" else "Surgical Mask Outdoors",
                "impact": "A well-fitted N95 is certified to filter ≥95% of particles; surgical masks leak around the edges (the simulator assumes ~92% vs ~38% real-world protection).",
            }
        )

    return {
        **iaq_sim,
        "weekly_co2_saved_kg": round(co2_saved, 1),
        # A mature tree absorbs ~22 kg CO2/year (European Commission estimate); see docs/ASSUMPTIONS.md.
        "annual_trees_equivalent": round((co2_saved * 52) / 22.0, 1),
        "estimated_monthly_savings_usd": round(monthly_savings, 0),
        "choice_explanations": explanations,
    }
