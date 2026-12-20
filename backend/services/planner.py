"""
"Plan my day": schedule a household's activities into the cleanest hours of the 24 h forecast.

The planner is a pure function of the forecast trajectory and the household profile (no I/O), so
every figure it returns can be reproduced by hand:

    dose (µg) = Σ_hours  PM2.5_forecast (µg/m³) × minutes_in_hour / 60 × 0.5 m³/h × breathing multiplier

For each activity, every whole-hour start inside its allowed clock window (which may wrap past
midnight) is scored by that dose. Activities are then placed greedily, the one with the most to gain
(worst minus best dose) first, each taking its lowest-dose start that does not overlap an hour already
taken; if every start overlaps, it keeps its lowest-dose start and is flagged ``overlaps``. The
saving is reported against the *worst* start in the same window, so "x% less smoke" compares two
real choices the household could make. All figures are labelled in ``assumptions`` and in
docs/ASSUMPTIONS.md.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from backend.models import (
    AirQualityData,
    DayPlan,
    ForecastPoint,
    HouseholdProfile,
    PlanActivityRequest,
    PlanAssumption,
    PlannedActivity,
    PlanTimelineHour,
)
from backend.services.aqi import get_aqi_metadata
from backend.services.profiles import resolve_profile

__all__ = [
    "ACTIVITIES",
    "ACTIVITY_IDS",
    "BREATHING_MULTIPLIER",
    "REST_BREATHING_M3_PER_H",
    "ActivitySpec",
    "build_day_plan",
    "plan_day",
]

Breathing = Literal["rest", "walking", "exercise"]
ActivityKind = Literal["outdoor", "ventilate", "cooking"]

REST_BREATHING_M3_PER_H = 0.5
"""Assumed adult breathing rate at rest (m³ of air per hour)."""

BREATHING_MULTIPLIER: dict[Breathing, float] = {"rest": 1.0, "walking": 2.0, "exercise": 3.0}
"""Assumed breathing-rate multipliers relative to rest."""

# AQI thresholds for tips: (mask / move indoors, keep windows shut). Sensitive households
# (children, elderly or asthma) switch one EPA band earlier.
_THRESHOLDS_GENERAL = (150, 100)
_THRESHOLDS_SENSITIVE = (100, 50)


@dataclass(frozen=True)
class ActivitySpec:
    """An allow-listed activity: duration, breathing level and default clock window [start, end)."""

    label: str
    duration_min: int
    breathing: Breathing
    kind: ActivityKind
    window: tuple[float, float]


ACTIVITIES: dict[str, ActivitySpec] = {
    "school_run": ActivitySpec("School run", 30, "walking", "outdoor", (7, 9.5)),
    "exercise": ActivitySpec("Outdoor exercise", 60, "exercise", "outdoor", (6, 21)),
    "errands": ActivitySpec("Errands", 60, "walking", "outdoor", (9, 20)),
    "ventilate": ActivitySpec("Air out the home", 20, "rest", "ventilate", (0, 24)),
    "cooking": ActivitySpec("Cooking", 60, "rest", "cooking", (17, 21)),
}
ACTIVITY_IDS: tuple[str, ...] = tuple(ACTIVITIES)


@dataclass(frozen=True)
class _Slot:
    """One candidate start: forecast offset and the dose an activity starting there would inhale."""

    offset: int
    dose: float


@dataclass(frozen=True)
class _Evaluated:
    """An activity with every feasible start scored."""

    order: int
    activity_id: str
    spec: ActivitySpec
    window: tuple[float, float]
    hours: int
    slots: list[_Slot]

    @property
    def best(self) -> _Slot:
        return min(self.slots, key=lambda s: (s.dose, s.offset))

    @property
    def worst(self) -> _Slot:
        return max(self.slots, key=lambda s: (s.dose, -s.offset))

    @property
    def potential(self) -> float:
        return self.worst.dose - self.best.dose


def _window_length(start: float, end: float) -> float:
    """Length in hours of a clock window; ``end <= start`` wraps past midnight."""
    return end - start if end > start else end + 24 - start


def _fits(clock_hour: int, duration_h: float, window: tuple[float, float]) -> bool:
    """Whether an activity starting at ``clock_hour`` lies entirely inside the clock window."""
    start, end = window
    rel = (clock_hour - start) % 24
    return rel + duration_h <= _window_length(start % 24, end) + 1e-9


def _dose(trajectory: Sequence[ForecastPoint], offset: int, spec: ActivitySpec) -> float:
    """Inhaled PM2.5 (µg) for an activity starting at forecast ``offset``."""
    rate = REST_BREATHING_M3_PER_H * BREATHING_MULTIPLIER[spec.breathing]
    total = 0.0
    remaining = spec.duration_min
    idx = offset
    while remaining > 0:
        minutes = min(60, remaining)
        total += trajectory[idx]["pm25"] * minutes / 60 * rate
        remaining -= minutes
        idx += 1
    return total


def _evaluate(trajectory: Sequence[ForecastPoint], order: int, request: PlanActivityRequest) -> _Evaluated:
    """Score every feasible whole-hour start for one activity."""
    spec = ACTIVITIES[request["id"]]
    window = request["window"] or spec.window
    hours = math.ceil(spec.duration_min / 60)
    duration_h = spec.duration_min / 60
    slots = [
        _Slot(offset, _dose(trajectory, offset, spec))
        for offset in range(len(trajectory) - hours + 1)
        if _fits(trajectory[offset]["hour"], duration_h, window)
    ]
    # Every window is at least one whole hour long and starts on the hour, and no activity lasts
    # more than an hour, so a 24 h trajectory always holds at least one feasible start.
    return _Evaluated(order, request["id"], spec, window, hours, slots)


def _clock(minutes: int) -> str:
    """Format minutes since midnight as HH:MM (wrapping at 24 h)."""
    minutes %= 24 * 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _pct_saved(dose: float, worst: float) -> int:
    return round((worst - dose) / worst * 100) if worst > 0 else 0


def _tip(
    spec: ActivitySpec,
    aqi: int,
    category: str,
    sensitive: bool,
    profile: HouseholdProfile,
    peak: ForecastPoint,
    peak_in_window: bool,
) -> str:
    """Plain-language advice for the chosen slot; sensitive households get stricter thresholds."""
    mask_at, shut_at = _THRESHOLDS_SENSITIVE if sensitive else _THRESHOLDS_GENERAL
    who = "everyone, especially children and anyone with asthma" if sensitive else "everyone"
    if spec.kind == "ventilate":
        if aqi > shut_at:
            alt = "run your purifier" if profile.get("has_purifier") else "use a fan with a MERV-13 filter"
            return f"Even the cleanest hour is {category} — keep windows shut and {alt} instead of airing out."
        return f"Open windows wide for about 20 minutes, then close them before the {peak['time_label']} smog peak."
    if spec.kind == "cooking":
        tip = "Use the hood or induction and keep lids on to cut cooking smoke."
        if peak_in_window:
            tip += f" Smog peaks at {peak['time_label']} — keep windows shut while cooking then."
        if aqi > shut_at:
            tip += " Outdoor air is poor, so vent through the hood rather than open windows."
        return tip
    if aqi > mask_at:
        if spec.breathing == "exercise":
            return f"Even the best hour is {category}: move the workout indoors or keep it light, and wear an N95 if you go out."
        return f"Even the best hour is {category}: a well-fitted N95 is advised for {who}."
    if aqi > shut_at:
        if spec.breathing == "exercise":
            return "Keep the intensity moderate and stay away from main roads — exercise roughly triples the air you breathe."
        return "Prefer side streets away from traffic; sensitive members should consider an N95."
    return "Relatively clean air at this time — no mask needed."


def _assumptions(sensitive: bool) -> list[PlanAssumption]:
    mask_at, shut_at = _THRESHOLDS_SENSITIVE if sensitive else _THRESHOLDS_GENERAL
    return [
        {"label": "Hourly PM2.5", "value": "24 h ML forecast for this city", "status": "Modelled"},
        {"label": "Breathing rate at rest", "value": f"{REST_BREATHING_M3_PER_H} m³/h", "status": "Assumption"},
        {
            "label": "Breathing multiplier",
            "value": "rest ×1 (airing out, cooking), walking ×2 (school run, errands), exercise ×3",
            "status": "Assumption",
        },
        {
            "label": "Exposure concentration",
            "value": "Outdoor PM2.5; for indoor activities it stands for the outdoor air let in (cooking smoke not counted)",
            "status": "Assumption",
        },
        {
            "label": "Scheduling",
            "value": "One person; most-to-gain activity placed first, later ones avoid hours already taken where possible",
            "status": "Assumption",
        },
        {
            "label": "Advice thresholds",
            "value": f"N95 / move indoors above AQI {mask_at}; keep windows shut above AQI {shut_at}"
            + (" (stricter: sensitive household)" if sensitive else ""),
            "status": "Assumption",
        },
    ]


def plan_day(
    trajectory: Sequence[ForecastPoint],
    profile: HouseholdProfile,
    activities: Sequence[PlanActivityRequest],
    *,
    city: str = "",
    data_source: str = "",
) -> DayPlan:
    """Schedule ``activities`` into the cleanest feasible hours of ``trajectory`` (pure function)."""
    resolved = resolve_profile(profile)
    sensitive = bool(resolved["has_children"] or resolved["has_elderly"] or resolved["has_asthma"])
    first_hour = trajectory[0]["hour"]
    peak = max(trajectory, key=lambda p: p["pm25"])  # first peak hour on ties

    evaluated = [_evaluate(trajectory, i, req) for i, req in enumerate(activities)]

    taken: set[int] = set()
    chosen: dict[int, tuple[_Slot, bool]] = {}
    for ev in sorted(evaluated, key=lambda e: (-e.potential, e.order)):
        free = [s for s in ev.slots if not taken.intersection(range(s.offset, s.offset + ev.hours))]
        slot = min(free or ev.slots, key=lambda s: (s.dose, s.offset))
        taken.update(range(slot.offset, slot.offset + ev.hours))
        chosen[ev.order] = (slot, not free)

    planned: list[tuple[int, PlannedActivity]] = []
    occupancy: dict[int, list[str]] = {}
    for ev in evaluated:
        slot, overlaps = chosen[ev.order]
        points = trajectory[slot.offset : slot.offset + ev.hours]
        aqi = max(p["aqi"] for p in points)
        category = get_aqi_metadata(aqi)["category"]
        start_hour = trajectory[slot.offset]["hour"]
        worst = ev.worst
        peak_in_window = _fits(peak["hour"], 1.0, ev.window)
        for idx in range(slot.offset, slot.offset + ev.hours):
            occupancy.setdefault(idx, []).append(ev.activity_id)
        planned.append(
            (
                slot.offset,
                {
                    "id": ev.activity_id,
                    "label": ev.spec.label,
                    "start": _clock(start_hour * 60),
                    "end": _clock(start_hour * 60 + ev.spec.duration_min),
                    "day": "today" if first_hour + slot.offset < 24 else "tomorrow",
                    "duration_min": ev.spec.duration_min,
                    "forecast_aqi": aqi,
                    "forecast_pm25": max(p["pm25"] for p in points),
                    "aqi_category": category,
                    "dose_ug": round(slot.dose, 1),
                    "worst_time": _clock(trajectory[worst.offset]["hour"] * 60),
                    "worst_dose_ug": round(worst.dose, 1),
                    "dose_saved_pct": _pct_saved(slot.dose, worst.dose),
                    "overlaps": overlaps,
                    "tip": _tip(ev.spec, aqi, category, sensitive, resolved, peak, peak_in_window),
                },
            )
        )

    total = sum(chosen[ev.order][0].dose for ev in evaluated)
    total_worst = sum(ev.worst.dose for ev in evaluated)
    timeline: list[PlanTimelineHour] = [
        {
            "hour": p["hour"],
            "time_label": p["time_label"],
            "aqi": p["aqi"],
            "aqi_category": get_aqi_metadata(p["aqi"])["category"],
            "activity_ids": occupancy.get(idx, []),
        }
        for idx, p in enumerate(trajectory)
    ]
    return {
        "city": city,
        "data_source": data_source,
        "sensitive_household": sensitive,
        "activities": [item for _, item in sorted(planned, key=lambda pair: pair[0])],
        "total_dose_ug": round(total, 1),
        "total_worst_dose_ug": round(total_worst, 1),
        "total_dose_saved_pct": _pct_saved(total, total_worst),
        "timeline": timeline,
        "assumptions": _assumptions(sensitive),
    }


def build_day_plan(air_data: AirQualityData, profile: HouseholdProfile, activities: Sequence[PlanActivityRequest]) -> DayPlan:
    """Plan the day on a city's forecast (thin adapter around :func:`plan_day`)."""
    return plan_day(
        air_data["ml_forecast"]["trajectory"],
        profile,
        activities,
        city=air_data["location"]["name"],
        data_source=air_data["data_source"],
    )
