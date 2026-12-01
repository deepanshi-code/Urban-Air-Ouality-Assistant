"""Side-by-side city comparison built on the cached telemetry service."""

from __future__ import annotations

import asyncio

from backend.models import AirQualityData, CityComparison, CompareResult
from backend.services.air_data import fetch_air_quality


def _summarise(data: AirQualityData) -> CityComparison:
    forecast = data["ml_forecast"]
    window = forecast["safe_ventilation_window"]
    return {
        "name": data["location"]["name"],
        "country": data["location"]["country"],
        "us_aqi": data["current"]["us_aqi"],
        "category": data["current"]["category"],
        "pm25": data["current"]["pm25"],
        "data_source": data["data_source"],
        "safe_window": f"{window['start_label']}–{window['end_label']}",
        "peak": {"time_label": forecast["peak_smog"]["time_label"], "aqi": forecast["peak_smog"]["aqi"]},
    }


async def compare_cities(names: list[str]) -> CompareResult:
    """Fetch every city concurrently and rank them from cleanest to most polluted (US AQI ascending)."""
    if not names:
        raise ValueError("compare_cities needs at least one city name.")
    readings = await asyncio.gather(*(fetch_air_quality(city=name) for name in names))
    rows = sorted((_summarise(data) for data in readings), key=lambda row: (row["us_aqi"], row["name"]))
    return {"cities": rows, "cleanest": rows[0]["name"], "most_polluted": rows[-1]["name"]}
