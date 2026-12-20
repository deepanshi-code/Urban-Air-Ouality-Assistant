"""
Typed payload contracts shared across the backend.

These `TypedDict`s describe the exact JSON shapes the API returns (and the validated shapes it
accepts), so mypy can check every producer and consumer against one definition. They are plain
dicts at runtime, which keeps `JSONResponse` serialisation free of conversion code.
"""

from __future__ import annotations

from typing import Literal, TypedDict

Language = Literal["en", "hi"]
RiskLevel = Literal["low", "moderate", "high", "severe"]
ChatRole = Literal["user", "assistant"]

# --------------------------------------------------------------------------- cities


class CityPreset(TypedDict):
    """A curated city with calibrated winter fallback readings (loaded from data/cities.json)."""

    name: str
    utc_offset_hours: float
    country: str
    region: str
    lat: float
    lon: float
    fallback_pm25: float
    fallback_pm10: float
    fallback_no2: float
    fallback_o3: float
    fallback_so2: float
    fallback_co: float
    fallback_temp_c: float
    fallback_humidity: float
    fallback_wind_kmh: float
    winter_note: str


class CitySummary(TypedDict):
    """A city search result (curated preset or geocoder hit)."""

    name: str
    country: str
    region: str
    lat: float
    lon: float
    preset: bool


# --------------------------------------------------------------------------- telemetry


class Location(TypedDict):
    """Resolved monitoring location."""

    name: str
    country: str
    lat: float
    lon: float
    winter_context: str


class AqiMetadata(TypedDict):
    """EPA severity category plus UI accent and plain-language guidance."""

    category: str
    tone: str
    hex: str
    summary: str
    mask_advice: str


class CurrentConditions(AqiMetadata):
    """Current pollutant readings plus derived health context."""

    us_aqi: int
    pm25: float
    pm10: float
    no2: float
    o3: float
    so2: float
    co: float
    dominant_pollutant: str
    cigarette_equivalent_per_day: float
    who_pm25_multiple: float


class Weather(TypedDict):
    """Current surface weather used by the forecaster."""

    temperature_c: float
    humidity_pct: float
    wind_speed_kmh: float


class Pollutant(TypedDict):
    """One pollutant row compared against its WHO 2021 guideline."""

    key: str
    name: str
    value: float
    unit: str
    who_limit: float
    role: str
    who_multiple: float


class ForecastPoint(TypedDict):
    """One hour of the 24 h ML forecast."""

    offset_hour: int
    hour: int
    time_label: str
    pm25: float
    aqi: int
    wind_kmh: float
    humidity_pct: float
    is_ventilation_safe: bool


class SafeWindow(TypedDict):
    """The cleanest consecutive 3-hour ventilation window."""

    start_label: str
    end_label: str
    avg_pm25: float
    avg_aqi: int


class ForecastExtreme(TypedDict):
    """A single notable forecast hour (peak smog or cleanest hour)."""

    time_label: str
    aqi: int
    pm25: float


class Forecast(TypedDict):
    """24 h PM2.5/AQI forecast with inversion risk and the derived windows."""

    inversion_risk_score: int
    inversion_level: str
    safe_ventilation_window: SafeWindow
    peak_smog: ForecastExtreme
    cleanest_hour: ForecastExtreme
    trajectory: list[ForecastPoint]


class AirQualityData(TypedDict):
    """Full telemetry payload returned by GET /api/air-quality."""

    location: Location
    updated_at: str
    data_source: str
    current: CurrentConditions
    weather: Weather
    pollutants: list[Pollutant]
    ml_forecast: Forecast


# --------------------------------------------------------------------------- household & recommendations


class HouseholdProfile(TypedDict, total=False):
    """Household profile. Partial when coming from a request; complete after merging defaults."""

    household_name: str
    household_size: int
    has_children: bool
    has_elderly: bool
    has_asthma: bool
    commute_mode: str
    cooking_fuel: str
    has_purifier: bool
    home_type: str
    budget_tier: str


class Recommendation(TypedDict):
    """One personalised action with quantified direct impact."""

    id: str
    category: str
    title: str
    short_label: str
    priority_score: int
    effort: str
    pm25_drop_ugm3: float
    lung_dose_drop_pct: int
    co2_saved_kg_week: float
    monthly_savings_usd: int
    why_it_works: str
    direct_impact_summary: str
    steps: list[str]


class TailoredFor(TypedDict):
    """Profile facets the recommendation ranking was tailored to."""

    household_size: int
    sensitive_care: bool
    commute_mode: str
    cooking_fuel: str


class SummaryMetrics(TypedDict):
    """Combined potential impact of the top recommendations."""

    potential_co2_saved_kg_week: float
    potential_monthly_savings_usd: int
    recommended_count: int


class RecommendationsResult(TypedDict):
    """Response of POST /api/recommendations."""

    city: str
    aqi: int
    tailored_for: TailoredFor
    summary_metrics: SummaryMetrics
    recommendations: list[Recommendation]


# --------------------------------------------------------------------------- what-if simulator


class WhatIfChoices(TypedDict, total=False):
    """Household choices for the indoor-air simulator (missing keys mean the baseline choice)."""

    cooking_fuel: str
    purifier_mode: str
    window_habit: str
    mask_type: str
    commute_mode: str
    home_type: str
    outdoor_hours: float


class HourlyComparison(TypedDict):
    """Indoor vs outdoor PM2.5 for one simulated hour."""

    time_label: str
    outdoor_pm25: float
    baseline_indoor_pm25: float
    optimized_indoor_pm25: float
    is_ventilation_safe: bool


class IndoorSimulation(TypedDict):
    """Output of the indoor mass-balance solver."""

    avg_outdoor_pm25: float
    baseline_avg_indoor_pm25: float
    scenario_avg_indoor_pm25: float
    baseline_daily_dose_ug: float
    scenario_daily_dose_ug: float
    lung_dose_reduction_pct: float
    baseline_cigarette_equiv: float
    scenario_cigarette_equiv: float
    hourly_comparison: list[HourlyComparison]


class ChoiceExplanation(TypedDict):
    """Why one selected choice helps."""

    choice: str
    impact: str


class WhatIfResult(IndoorSimulation):
    """Response of POST /api/what-if."""

    weekly_co2_saved_kg: float
    annual_trees_equivalent: float
    estimated_monthly_savings_usd: float
    choice_explanations: list[ChoiceExplanation]


# --------------------------------------------------------------------------- day planner


class PlanActivityRequest(TypedDict):
    """A validated activity to schedule: allow-listed id plus an optional preferred clock window."""

    id: str
    window: tuple[int, int] | None


class PlannedActivity(TypedDict):
    """One scheduled activity with its modelled inhaled dose versus the worst time in its window."""

    id: str
    label: str
    start: str
    end: str
    day: Literal["today", "tomorrow"]
    duration_min: int
    forecast_aqi: int
    forecast_pm25: float
    aqi_category: str
    dose_ug: float
    worst_time: str
    worst_dose_ug: float
    dose_saved_pct: int
    overlaps: bool
    tip: str


class PlanTimelineHour(TypedDict):
    """One forecast hour of the plan timeline with the activities scheduled in it."""

    hour: int
    time_label: str
    aqi: int
    aqi_category: str
    activity_ids: list[str]


class PlanAssumption(TypedDict):
    """A labelled figure used by the planner (see docs/ASSUMPTIONS.md)."""

    label: str
    value: str
    status: Literal["Sourced", "Modelled", "Assumption"]


class DayPlan(TypedDict):
    """Response of POST /api/plan."""

    city: str
    data_source: str
    sensitive_household: bool
    activities: list[PlannedActivity]
    total_dose_ug: float
    total_worst_dose_ug: float
    total_dose_saved_pct: int
    timeline: list[PlanTimelineHour]
    assumptions: list[PlanAssumption]


class FeatureImportance(TypedDict):
    """One feature's share of the gradient-boosting model's importance."""

    feature: str
    importance_pct: float


class ErrorMetrics(TypedDict):
    """Point-forecast error metrics on the held-out test set."""

    mae_ugm3: float
    rmse_ugm3: float
    r2_score: float


class HorizonError(TypedDict):
    """Mean absolute error of the model and the persistence baseline at one lead time."""

    horizon_h: int
    model_mae_ugm3: float
    persistence_mae_ugm3: float


class BenchmarkMethod(TypedDict):
    """Test-window scores of the model or one baseline (see docs/BENCHMARK.md)."""

    key: str
    label: str
    mae_ugm3: float
    rmse_ugm3: float
    r2_score: float
    bias_ugm3: float  # mean of forecast - observed
    aqi_category_accuracy: float  # share of forecasts in the observed US-EPA AQI category


class BenchmarkHorizon(TypedDict):
    """Model skill at one lead time against persistence and the best baseline at that lead time."""

    horizon_h: int
    blend_weight: float  # weight on the gradient-boosting model (1 - weight on persistence)
    model_mae_ugm3: float
    persistence_mae_ugm3: float
    best_baseline: str
    best_baseline_mae_ugm3: float
    skill_vs_persistence: float
    skill_vs_best_baseline: float


class BenchmarkSummary(TypedDict):
    """Compact benchmark served in the model card; the full report is backend/data/training/benchmark.json."""

    methods: list[BenchmarkMethod]
    horizons: list[BenchmarkHorizon]
    best_baseline: str
    skill_vs_best_baseline: float
    blend_note: str
    protocol: str


class DateRange(TypedDict):
    """Inclusive UTC date range (ISO dates)."""

    start: str
    end: str


class TrainingDataInfo(TypedDict):
    """Provenance of the data the forecaster was trained and evaluated on."""

    cities: list[str]
    date_range: DateRange | None
    hours: int
    rows: int


class Equations(TypedDict):
    """Human-readable governing equations shown in the Model Lab."""

    dispersion: str
    indoor_ode: str


class ModelExplainability(TypedDict):
    """Model card served by ``/api/ml/explain``."""

    model_name: str
    algorithm: str
    data_source: str
    r2_score: float
    mae_ugm3: float
    rmse_ugm3: float
    training_samples: int
    test_samples: int
    feature_importances: list[FeatureImportance]
    equations: Equations
    training_data: TrainingDataInfo
    evaluation: str
    baseline: ErrorMetrics
    skill_vs_persistence: float
    mae_by_horizon: list[HorizonError]
    benchmark: BenchmarkSummary | None  # None in synthetic fallback mode


# --------------------------------------------------------------------------- assistant


class ChatTurn(TypedDict):
    """One validated prior chat turn."""

    role: ChatRole
    content: str


class ImpactCard(TypedDict):
    """A small label/value stat shown under an assistant reply."""

    label: str
    value: str


class ChatReply(TypedDict):
    """Response of POST /api/chat."""

    engine: str
    headline: str
    reply: str
    impact_cards: list[ImpactCard]
    suggested_followups: list[str]


class BriefingAction(TypedDict):
    """One timed action in the daily briefing."""

    title: str
    when: str
    why: str
    impact: str


class Briefing(TypedDict):
    """Response of POST /api/briefing."""

    generated_by: Literal["gemini", "local"]
    engine: str
    language: Language
    headline: str
    summary: str
    risk_level: RiskLevel
    actions: list[BriefingAction]


class GenAICallStatus(TypedDict):
    """Outcome of the most recent Gemini call (exposed by /api/health). Never contains raw errors."""

    state: str
    reason: str | None
    model: str | None
    checked_at: str | None
    error_code: int | None
    error_type: str | None


# --------------------------------------------------------------------------- city comparison


class PeakSummary(TypedDict):
    """Forecast peak used in the city comparison."""

    time_label: str
    aqi: int


class CityComparison(TypedDict):
    """One row of GET /api/compare."""

    name: str
    country: str
    us_aqi: int
    category: str
    pm25: float
    data_source: str
    safe_window: str
    peak: PeakSummary


class CompareResult(TypedDict):
    """Response of GET /api/compare."""

    cities: list[CityComparison]
    cleanest: str
    most_polluted: str


# --------------------------------------------------------------------------- persistence


class TrackerAction(TypedDict):
    """A validated habit-tracker action toggle."""

    action_id: str
    title: str
    category: str
    city: str
    pm25_saved_ugm3: float
    co2_saved_kg: float


class TrackerLog(TrackerAction):
    """A stored tracker action row."""

    id: int
    completed_date: str
    created_at: str


class TrackerState(TypedDict):
    """Response of GET/POST /api/tracker."""

    today_completed_ids: list[str]
    total_actions_completed: int
    total_co2_saved_kg: float
    total_pm25_avoided_ugm3: float
    streak_days: int
    recent_logs: list[TrackerLog]


class ReportInput(TypedDict):
    """A validated new community report."""

    city: str
    neighborhood: str
    report_type: str
    severity: str
    description: str
    author: str


class CommunityReport(ReportInput):
    """A stored community report."""

    id: int
    upvotes: int
    created_at: str
