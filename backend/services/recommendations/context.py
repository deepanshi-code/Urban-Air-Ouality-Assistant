"""
Shared, immutable inputs for recommendation builders.

`RecommendationContext` is derived once per request from telemetry plus the household profile,
so every builder reads the same resolved values and boolean flags.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from backend.models import AirQualityData, ForecastExtreme, HouseholdProfile, Recommendation, SafeWindow
from backend.services.profiles import resolve_profile

__all__ = [
    "CATEGORY_ALTERNATIVE",
    "CATEGORY_INDOOR",
    "CATEGORY_ROUTINE",
    "RecommendationBuilder",
    "RecommendationContext",
]

CATEGORY_ROUTINE = "Low-Emission Daily Routine"
CATEGORY_INDOOR = "Indoor Air Quality Hack"
CATEGORY_ALTERNATIVE = "Sustainable Alternative"


@dataclass(frozen=True)
class RecommendationContext:
    """Everything a recommendation builder needs, derived once per request."""

    city: str
    aqi: int
    pm25: float
    no2: float
    safe_window: SafeWindow
    peak: ForecastExtreme
    inversion_level: str
    profile: HouseholdProfile

    @classmethod
    def from_inputs(cls, air_data: AirQualityData, profile: HouseholdProfile) -> RecommendationContext:
        """Build the context from telemetry and a (possibly partial) household profile."""
        forecast = air_data["ml_forecast"]
        return cls(
            city=air_data["location"]["name"],
            aqi=air_data["current"]["us_aqi"],
            pm25=air_data["current"]["pm25"],
            no2=air_data["current"]["no2"],
            safe_window=forecast["safe_ventilation_window"],
            peak=forecast["peak_smog"],
            inversion_level=forecast["inversion_level"],
            profile=resolve_profile(profile),
        )

    @property
    def sensitive_group(self) -> bool:
        """Household includes children, elderly members or someone with asthma."""
        p = self.profile
        return p["has_children"] or p["has_elderly"] or p["has_asthma"]

    @property
    def severe_smog(self) -> bool:
        """US AQI is in the 'Unhealthy' band or worse."""
        return self.aqi >= 151

    @property
    def combustion_cooking(self) -> bool:
        """Household cooks with gas or biomass."""
        return self.profile["cooking_fuel"] in ("gas", "biomass")

    @property
    def drives(self) -> bool:
        """Household commutes by car."""
        return self.profile["commute_mode"] == "car"

    @property
    def has_purifier(self) -> bool:
        """Household already owns an air purifier."""
        return self.profile["has_purifier"]


RecommendationBuilder = Callable[[RecommendationContext], Recommendation]
