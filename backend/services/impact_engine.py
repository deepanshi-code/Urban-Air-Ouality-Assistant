"""
Tailored Recommendations & Direct Choice Impact Engine (facade).

Kept as a stable import path for callers. The implementation lives in:

- `backend.services.recommendations` — the recommendation context, builder registry and ranking;
- `backend.services.what_if` — the what-if choice simulator and its constants.
"""

from __future__ import annotations

from backend.services.profiles import DEFAULT_PROFILE
from backend.services.recommendations import RECOMMENDATION_BUILDERS, RecommendationContext, build_recommendations
from backend.services.what_if import BASELINE_CHOICES, run_what_if_simulation

__all__ = [
    "BASELINE_CHOICES",
    "DEFAULT_PROFILE",
    "RECOMMENDATION_BUILDERS",
    "RecommendationContext",
    "build_recommendations",
    "run_what_if_simulation",
]
