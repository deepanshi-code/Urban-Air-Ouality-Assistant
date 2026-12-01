"""Household profile defaults and helpers shared by recommendations, the assistant and storage."""

from __future__ import annotations

import hashlib
import json

from backend.models import HouseholdProfile

DEFAULT_PROFILE: HouseholdProfile = {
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


def resolve_profile(profile: HouseholdProfile) -> HouseholdProfile:
    """Return a complete profile: the given fields layered over the defaults."""
    return {**DEFAULT_PROFILE, **profile}


def profile_fingerprint(profile: HouseholdProfile) -> str:
    """Stable short hash of a resolved profile, used as part of cache keys (no raw data in keys)."""
    canonical = json.dumps(resolve_profile(profile), sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]
