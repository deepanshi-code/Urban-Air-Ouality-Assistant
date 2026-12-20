"""
Health-facing interpretation of readings: US AQI category metadata and WHO pollutant comparison.

Pure functions with no I/O, shared by the telemetry service and the UI payloads.
"""

from __future__ import annotations

from backend.models import AqiMetadata, Pollutant
from backend.services.open_meteo import Readings

__all__ = ["build_pollutants", "get_aqi_metadata"]


def get_aqi_metadata(aqi: int) -> AqiMetadata:
    """Return EPA severity category, UI accent token, and plain-language guidance."""
    if aqi <= 50:
        return {
            "category": "Good",
            "tone": "emerald",
            "hex": "#22C55E",
            "summary": "Clean air — ideal for open-window cross-ventilation and outdoor family activity.",
            "mask_advice": "No mask needed",
        }
    if aqi <= 100:
        return {
            "category": "Moderate",
            "tone": "amber",
            "hex": "#EAB308",
            "summary": "Acceptable overall; sensitive individuals (asthma, toddlers) should pace vigorous outdoor play.",
            "mask_advice": "Optional for sensitive groups near busy roads",
        }
    if aqi <= 150:
        return {
            "category": "Unhealthy for Sensitive Groups",
            "tone": "orange",
            "hex": "#F97316",
            "summary": "Children, elderly, and asthma/heart households should shorten outdoor exertion and filter indoor air.",
            "mask_advice": "KN95/N95 recommended for sensitive groups",
        }
    if aqi <= 200:
        return {
            "category": "Unhealthy",
            "tone": "rose",
            "hex": "#EF4444",
            "summary": "Everyone begins experiencing respiratory strain. Shift exercise indoors and keep windows sealed outside clean windows.",
            "mask_advice": "N95/KN95 strongly advised outdoors",
        }
    if aqi <= 300:
        return {
            "category": "Very Unhealthy",
            "tone": "crimson",
            "hex": "#DC2626",
            "summary": "Severe urban smog episode. Avoid outdoor exertion, run HEPA/DIY filtration continuously, and eliminate indoor smoke sources.",
            "mask_advice": "Well-fitted N95/FFP2 mandatory outdoors",
        }
    return {
        "category": "Hazardous",
        "tone": "purple",
        "hex": "#9333EA",
        "summary": "Emergency smog conditions. Stay indoors with active filtration, seal door drafts, and postpone non-essential trips.",
        "mask_advice": "Certified N95/P100 essential if stepping outside",
    }


def _pollutant(key: str, name: str, value: float, who_limit: float, role: str) -> Pollutant:
    """One pollutant row with its multiple of the WHO guideline level."""
    return {
        "key": key,
        "name": name,
        "value": value,
        "unit": "µg/m³",
        "who_limit": who_limit,
        "role": role,
        "who_multiple": round(value / who_limit, 1),
    }


def build_pollutants(r: Readings) -> list[Pollutant]:
    """Pollutant table compared against WHO 2021 air quality guideline levels."""
    return [
        _pollutant("pm25", "PM2.5", r["pm25"], 15.0, "Fine soot & smog particles penetrating deep into alveoli & bloodstream"),
        _pollutant("pm10", "PM10", r["pm10"], 45.0, "Coarse road dust, construction silica, and ash irritating airways"),
        _pollutant("no2", "NO₂", r["no2"], 25.0, "Traffic exhaust & gas-stove combustion gas triggering asthma"),
        _pollutant("o3", "O₃", r["o3"], 100.0, "Ground-level ozone formed by sunlight reacting with vehicle emissions"),
        _pollutant("so2", "SO₂", r["so2"], 40.0, "Industrial & coal/diesel sulfur emissions causing bronchospasm"),
        _pollutant("co", "CO", r["co"], 4000.0, "Incomplete combustion gas reducing oxygen delivery in blood"),
    ]
