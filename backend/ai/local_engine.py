"""
Local grounded NLG engine: deterministic, zero-key answers built from telemetry, the ML forecast
and the recommendation engine. Used when Gemini is not configured, times out, errors, or returns
an empty/blocked/invalid answer, so the app never breaks without a key.
"""

from __future__ import annotations

from backend.models import (
    AirQualityData,
    Briefing,
    BriefingAction,
    ChatReply,
    HouseholdProfile,
    ImpactCard,
    Language,
    Recommendation,
    RiskLevel,
)
from backend.services.impact_engine import build_recommendations
from backend.services.profiles import resolve_profile

LOCAL_ENGINE_NAME = "Local Atmospheric AI Engine (ML + Grounded NLG)"

SUGGESTED_FOLLOWUPS = [
    "How do I build a $45 DIY air purifier?",
    "Plan a safe school & commute routine today",
    "How much does gas vs induction cooking affect indoor PM2.5?",
]

_SENSITIVE_KEYWORDS = ("school", "child", "kid", "asthma", "elderly", "inhaler", "breath")
_INDOOR_KEYWORDS = ("diy", "purifier", "indoor", "hack", "cook", "kitchen", "window", "plant")
_COMMUTE_KEYWORDS = ("commute", "metro", "car", "bike", "exercise", "run", "walk", "sustainable", "co2")


def _sensitive_reply(air_data: AirQualityData, p: HouseholdProfile) -> tuple[str, str, list[ImpactCard]]:
    loc, cur = air_data["location"], air_data["current"]
    win, peak = air_data["ml_forecast"]["safe_ventilation_window"], air_data["ml_forecast"]["peak_smog"]
    headline = f"Family & Sensitive-Airways Plan for {loc['name']} (AQI {cur['us_aqi']})"
    reply = (
        f"With **{loc['name']}** currently at **AQI {cur['us_aqi']} ({cur['category']})** and PM2.5 at "
        f"**{cur['pm25']} µg/m³** ({cur['who_pm25_multiple']}× WHO safe limit), sensitive lungs need extra shielding today.\n\n"
        f"**1. School & Outdoor Timing:** Keep morning drops brisk—avoid lingering at idling school gates. "
        f"Schedule any outdoor play strictly around **{win['start_label']}–{win['end_label']}** when our ML model predicts "
        f"the inversion lifts (AQI dips to ~{win['avg_aqi']}).\n"
        f"**2. Protective Gear & Transit:** Use a snug child-sized **KN95/KF94** outdoors (N95-class masks are certified to filter **≥95%** of particles when well fitted) "
        f"and switch car AC to **Recirculate** so cabin PM2.5 drops by ~60%.\n"
        f"**3. Bedroom Clean Zone Tonight:** Peak smog hits around **{peak['time_label']} (AQI {peak['aqi']})**. "
        f"Seal bedroom windows by 17:30 and run {'your HEPA purifier on Medium-High' if p['has_purifier'] else 'a DIY MERV-13 box fan filter'} "
        f"to cut sleeping PM2.5 exposure by **~48%**."
    )
    cards: list[ImpactCard] = [
        {"label": "Lung Dose Saved", "value": f"-{round(cur['pm25'] * 0.52, 1)} µg/m³ indoors"},
        {"label": "Mask Protection", "value": "≥95% filtration (fitted N95)"},
        {"label": "Safe Window", "value": f"{win['start_label']} – {win['end_label']}"},
    ]
    return headline, reply, cards


def _indoor_reply(air_data: AirQualityData, p: HouseholdProfile) -> tuple[str, str, list[ImpactCard]]:
    loc, cur = air_data["location"], air_data["current"]
    win, peak = air_data["ml_forecast"]["safe_ventilation_window"], air_data["ml_forecast"]["peak_smog"]
    headline = f"High-Impact Indoor Air Quality Hacks for Your {p['home_type'].title()}"
    cook_note = (
        "Your **gas stove** releases intense NO₂ and ultrafine particle spikes during dinner prep—switch to an **induction burner or electric kettle/air-fryer** tonight or run your exhaust hood 5 minutes early."
        if p["cooking_fuel"] in ("gas", "biomass")
        else "Keep running your **electric/induction cooking + exhaust hood** discipline so indoor NO₂ stays low."
    )
    reply = (
        f"When {loc['name']} hits **PM2.5 {cur['pm25']} µg/m³**, indoor air typically reaches 60–80% of outdoor smog unless actively managed.\n\n"
        f"**1. DIY Corsi-Rosenthal Filter (~$45):** Tape four 20×20 MERV-13 furnace filters into a cube with a 20-inch box fan on top. "
        f"It typically delivers 200+ m³/h of clean air (published DIY tests vary widely) at a fraction of a commercial purifier's price, and our indoor model estimates it can cut indoor PM2.5 by **~48%**.\n"
        f"**2. Smart Window Rule:** Keep windows sealed during peak inversion ({peak['time_label']}), and cross-ventilate for just 20 minutes during **{win['start_label']}–{win['end_label']}**.\n"
        f"**3. Kitchen & Dust Control:** {cook_note} Also damp-mop floors instead of dry sweeping, and skip candles/incense."
    )
    cards: list[ImpactCard] = [
        {"label": "Indoor PM2.5 Drop", "value": f"-{round(cur['pm25'] * 0.50, 1)} µg/m³"},
        {"label": "Cooking NO₂ Cut", "value": "Up to -75% peak spike"},
        {"label": "Weekly CO₂e Saved", "value": "6.8 kg (Induction swap)"},
    ]
    return headline, reply, cards


def _commute_reply(air_data: AirQualityData) -> tuple[str, str, list[ImpactCard]]:
    loc, cur = air_data["location"], air_data["current"]
    win = air_data["ml_forecast"]["safe_ventilation_window"]
    headline = f"Low-Emission Routine & Commute Impact in {loc['name']}"
    exercise = (
        "shift cardio indoors today so heavy breathing does not pull PM2.5 deep into alveoli."
        if cur["us_aqi"] > 120
        else "moderate outdoor exercise is safe during the midday dispersion window."
    )
    reply = (
        f"Every urban trip shapes both your personal lung dose and your block's winter smog load.\n\n"
        f"**1. Shift Cold-Start Car Trips:** Winter cold starts emit 3–5× higher NOₓ and hydrocarbons. Moving 3 weekly commutes to **metro/rail or a 3-family carpool** saves **~24.5 kg CO₂e/week** and ~$65/month.\n"
        f"**2. Route & Timing Choice:** Walking or cycling along side streets instead of main arterials cuts personal PM2.5 & black-carbon exposure by **30–40%**. "
        f"Best outdoor window today is **{win['start_label']}–{win['end_label']}** (predicted AQI **{win['avg_aqi']}**).\n"
        f"**3. High-AQI Exercise Rule:** At AQI **{cur['us_aqi']}**, {exercise}"
    )
    cards: list[ImpactCard] = [
        {"label": "CO₂e Avoided", "value": "24.5 kg / week"},
        {"label": "Side-Street Route", "value": "-35% street PM2.5"},
        {"label": "Monthly Savings", "value": "~$65 in fuel/parking"},
    ]
    return headline, reply, cards


def _general_reply(air_data: AirQualityData, p: HouseholdProfile) -> tuple[str, str, list[ImpactCard]]:
    loc, cur, ml = air_data["location"], air_data["current"], air_data["ml_forecast"]
    win, peak = ml["safe_ventilation_window"], ml["peak_smog"]
    top = build_recommendations(air_data, p)["recommendations"][:3]
    headline = f"Today's Briefing for {loc['name']} — AQI {cur['us_aqi']} ({cur['category']})"
    bullets = "\n".join(
        f"**{i + 1}. {r['title']}** *({r['category']})*\n   → *Direct Impact:* {r['direct_impact_summary']}"
        for i, r in enumerate(top)
    )
    reply = (
        f"Right now **{loc['name']}** is experiencing **{cur['category']}** air (**AQI {cur['us_aqi']}**, PM2.5 **{cur['pm25']} µg/m³**, "
        f"~**{cur['cigarette_equivalent_per_day']}** cigarette-equivalents/day). Thermal inversion risk is **{ml['inversion_level']} ({ml['inversion_risk_score']}/100)**.\n\n"
        f"**Your Top 3 Tailored Actions Today:**\n{bullets}\n\n"
        f"**ML Ventilation Tip:** Open windows briefly only between **{win['start_label']}–{win['end_label']}** (AQI ~{win['avg_aqi']}), and seal up before **{peak['time_label']}** (peak AQI ~{peak['aqi']})."
    )
    cards: list[ImpactCard] = [
        {"label": "Peak Smog", "value": f"{peak['time_label']} (AQI {peak['aqi']})"},
        {"label": "Best Air Window", "value": f"{win['start_label']} – {win['end_label']}"},
        {"label": "Top Choice Impact", "value": f"-{top[0]['lung_dose_drop_pct']}% lung dose"},
    ]
    return headline, reply, cards


def local_chat_reply(message: str, air_data: AirQualityData, profile: HouseholdProfile) -> ChatReply:
    """Route the question to an intent template (sensitive airways, indoor, commute, general briefing)."""
    q = message.lower()
    p = resolve_profile(profile)
    if any(k in q for k in _SENSITIVE_KEYWORDS):
        headline, reply, cards = _sensitive_reply(air_data, p)
    elif any(k in q for k in _INDOOR_KEYWORDS):
        headline, reply, cards = _indoor_reply(air_data, p)
    elif any(k in q for k in _COMMUTE_KEYWORDS):
        headline, reply, cards = _commute_reply(air_data)
    else:
        headline, reply, cards = _general_reply(air_data, p)
    return {
        "engine": LOCAL_ENGINE_NAME,
        "headline": headline,
        "reply": reply,
        "impact_cards": cards,
        "suggested_followups": list(SUGGESTED_FOLLOWUPS),
    }


# --------------------------------------------------------------------------- daily briefing


def risk_level_for_aqi(aqi: int) -> RiskLevel:
    """Household risk band from US AQI: <=100 low, <=150 moderate, <=200 high, else severe."""
    if aqi <= 100:
        return "low"
    if aqi <= 150:
        return "moderate"
    if aqi <= 200:
        return "high"
    return "severe"


_RISK_PHRASES: dict[RiskLevel, str] = {
    "low": "a good day to air out the home",
    "moderate": "pace outdoor time for sensitive family members",
    "high": "limit outdoor exertion and filter indoor air",
    "severe": "stay indoors with filtration and mask up outside",
}


def _first_sentence(text: str) -> str:
    head, sep, _ = text.partition(". ")
    return head + "." if sep else text


def _timing_for(rec: Recommendation, peak_label: str) -> str:
    timings = {
        "indoor-purifier-or-crbox": f"Before the {peak_label} smog peak",
        "alt-induction-cooking": "At meal times",
        "alt-metro-trip-chain": "Next commute",
        "indoor-wet-mop-zero-smoke": "This evening",
        "routine-n95-hydration-timing": "Whenever outdoors",
        "alt-community-zero-burn": "This week",
    }
    return timings.get(rec["id"], "Today")


def local_briefing(air_data: AirQualityData, profile: HouseholdProfile, language: Language = "en") -> Briefing:
    """
    Deterministic daily briefing from the forecast windows and the top-ranked recommendations.

    The text is English; `language` is reported as "en" because no Hindi template exists locally.
    """
    del language  # the local engine only writes English
    loc, cur, ml = air_data["location"], air_data["current"], air_data["ml_forecast"]
    win, peak = ml["safe_ventilation_window"], ml["peak_smog"]
    risk = risk_level_for_aqi(cur["us_aqi"])
    window = f"{win['start_label']}–{win['end_label']}"

    actions: list[BriefingAction] = [
        {
            "title": "Air out the home only in the clean window",
            "when": window,
            "why": f"The ML forecast puts the cleanest 3 hours at {window} (avg AQI {win['avg_aqi']}), versus AQI {peak['aqi']} at {peak['time_label']}.",
            "impact": f"Avoids roughly {round(max(4.0, peak['pm25'] - win['avg_pm25']), 1)} µg/m³ of peak-smog PM2.5 drifting indoors.",
        }
    ]
    action_count = 4 if risk in ("high", "severe") else 3
    recommendations = build_recommendations(air_data, profile)["recommendations"]
    for rec in recommendations:
        if len(actions) >= action_count:
            break
        if rec["id"] == "routine-smart-ventilation":
            continue  # already covered by the clean-window action above
        actions.append(
            {
                "title": rec["short_label"],
                "when": _timing_for(rec, peak["time_label"]),
                "why": _first_sentence(rec["why_it_works"]),
                "impact": rec["direct_impact_summary"],
            }
        )

    return {
        "generated_by": "local",
        "engine": LOCAL_ENGINE_NAME,
        "language": "en",
        "headline": f"{loc['name']}: AQI {cur['us_aqi']} ({cur['category']}) — {_RISK_PHRASES[risk]}",
        "summary": (
            f"PM2.5 is {cur['pm25']} µg/m³, {cur['who_pm25_multiple']}× the WHO guideline, with {ml['inversion_level'].lower()} "
            f"inversion risk. Smog peaks around {peak['time_label']} (AQI {peak['aqi']}); the cleanest window is {window} "
            f"(avg AQI {win['avg_aqi']})."
        ),
        "risk_level": risk,
        "actions": actions,
    }
