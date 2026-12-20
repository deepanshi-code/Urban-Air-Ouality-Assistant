export interface PollutantItem {
  key: string;
  name: string;
  value: number;
  unit: string;
  who_limit: number;
  who_multiple: number;
  role: string;
}

export interface ForecastPoint {
  offset_hour: number;
  hour: number;
  time_label: string;
  pm25: number;
  aqi: number;
  wind_kmh: number;
  humidity_pct: number;
  is_ventilation_safe: boolean;
}

export interface AirQualityData {
  location: {
    name: string;
    country: string;
    lat: number;
    lon: number;
    winter_context: string;
  };
  updated_at: string;
  data_source: string;
  current: {
    us_aqi: number;
    pm25: number;
    pm10: number;
    no2: number;
    o3: number;
    so2: number;
    co: number;
    dominant_pollutant: string;
    cigarette_equivalent_per_day: number;
    who_pm25_multiple: number;
    category: string;
    tone: string;
    hex: string;
    summary: string;
    mask_advice: string;
  };
  weather: {
    temperature_c: number;
    humidity_pct: number;
    wind_speed_kmh: number;
  };
  pollutants: PollutantItem[];
  ml_forecast: {
    inversion_risk_score: number;
    inversion_level: string;
    safe_ventilation_window: {
      start_label: string;
      end_label: string;
      avg_pm25: number;
      avg_aqi: number;
    };
    peak_smog: {
      time_label: string;
      aqi: number;
      pm25: number;
    };
    cleanest_hour: {
      time_label: string;
      aqi: number;
      pm25: number;
    };
    trajectory: ForecastPoint[];
  };
}

export interface HouseholdProfile {
  household_name: string;
  household_size: number;
  has_children: boolean;
  has_elderly: boolean;
  has_asthma: boolean;
  commute_mode: 'car' | 'metro' | 'bike_walk' | 'wfh';
  cooking_fuel: 'gas' | 'induction' | 'electric_hood' | 'biomass';
  has_purifier: boolean;
  home_type: 'apartment' | 'house';
  budget_tier: 'low' | 'moderate' | 'flexible';
}

export interface RecommendationItem {
  id: string;
  category: 'Indoor Air Quality Hack' | 'Low-Emission Daily Routine' | 'Sustainable Alternative' | string;
  title: string;
  short_label: string;
  priority_score: number;
  effort: string;
  pm25_drop_ugm3: number;
  lung_dose_drop_pct: number;
  co2_saved_kg_week: number;
  monthly_savings_usd: number;
  why_it_works: string;
  direct_impact_summary: string;
  steps: string[];
}

export interface RecommendationsResponse {
  city: string;
  aqi: number;
  summary_metrics: {
    potential_co2_saved_kg_week: number;
    potential_monthly_savings_usd: number;
    recommended_count: number;
  };
  recommendations: RecommendationItem[];
}

export interface WhatIfResult {
  avg_outdoor_pm25: number;
  baseline_avg_indoor_pm25: number;
  scenario_avg_indoor_pm25: number;
  baseline_daily_dose_ug: number;
  scenario_daily_dose_ug: number;
  lung_dose_reduction_pct: number;
  baseline_cigarette_equiv: number;
  scenario_cigarette_equiv: number;
  weekly_co2_saved_kg: number;
  annual_trees_equivalent: number;
  estimated_monthly_savings_usd: number;
  choice_explanations: Array<{ choice: string; impact: string }>;
  hourly_comparison: Array<{
    time_label: string;
    outdoor_pm25: number;
    baseline_indoor_pm25: number;
    optimized_indoor_pm25: number;
    is_ventilation_safe: boolean;
  }>;
}

export interface LocationPayload {
  city?: string;
  lat?: number;
  lon?: number;
  country?: string;
}

export interface HealthStatus {
  status: string;
  service: string;
  version: string;
  ml_model_ready: boolean;
  ml_r2: number | null;
  genai: {
    enabled: boolean;
    model: string;
  };
}

export type GenAIStatus = HealthStatus['genai'];

export interface WhatIfChoices {
  cooking_fuel: string;
  purifier_mode: string;
  window_habit: string;
  mask_type: string;
  commute_mode: string;
  home_type: HouseholdProfile['home_type'];
  outdoor_hours: number;
}

export interface ChatTurn {
  role: 'user' | 'assistant';
  content: string;
}

export interface ChatResponse {
  engine: string;
  headline: string;
  reply: string;
  impact_cards: Array<{ label: string; value: string }>;
  suggested_followups: string[];
}

export interface ChatMessage extends ChatTurn {
  headline?: string;
  engine?: string;
  /** Set when the answer could not honour the request, e.g. Hindi asked but the local engine answered. */
  notice?: 'hindi-unavailable';
  impact_cards?: Array<{ label: string; value: string }>;
  suggested_followups?: string[];
}

export interface TrackerState {
  today_completed_ids: string[];
  total_actions_completed: number;
  total_co2_saved_kg: number;
  total_pm25_avoided_ugm3: number;
  streak_days: number;
  recent_logs: Array<{
    id: number;
    action_id: string;
    title: string;
    category: string;
    city: string;
    pm25_saved_ugm3: number;
    co2_saved_kg: number;
    completed_date: string;
    created_at: string;
  }>;
}

export interface CommunityReport {
  id: number;
  city: string;
  neighborhood: string;
  report_type: string;
  severity: string;
  description: string;
  author: string;
  upvotes: number;
  created_at: string;
}

/** Hold-out error metrics (µg/m³ for MAE/RMSE). */
export interface ErrorMetrics {
  mae_ugm3: number;
  rmse_ugm3: number;
  r2_score: number;
}

/** Model vs persistence-baseline MAE at one forecast lead time. */
export interface HorizonError {
  horizon_h: number;
  model_mae_ugm3: number;
  persistence_mae_ugm3: number;
}

/** Test-window scores of the model or one baseline (see docs/BENCHMARK.md). */
export interface BenchmarkMethod {
  key: string;
  label: string;
  mae_ugm3: number;
  rmse_ugm3: number;
  r2_score: number;
  /** Mean of forecast − observed (µg/m³); negative means under-forecasting. */
  bias_ugm3: number;
  /** Share (0–1) of forecasts in the observed US-EPA AQI category. */
  aqi_category_accuracy: number;
}

/** Model skill at one lead time against persistence and the best baseline at that lead time. */
export interface BenchmarkHorizon {
  horizon_h: number;
  /** Weight on the gradient-boosting model; the rest is persistence. */
  blend_weight: number;
  model_mae_ugm3: number;
  persistence_mae_ugm3: number;
  best_baseline: string;
  best_baseline_mae_ugm3: number;
  skill_vs_persistence: number;
  skill_vs_best_baseline: number;
}

/** Compact benchmark from the model card; null in synthetic fallback mode. */
export interface BenchmarkSummary {
  methods: BenchmarkMethod[];
  horizons: BenchmarkHorizon[];
  best_baseline: string;
  skill_vs_best_baseline: number;
  blend_note: string;
  protocol: string;
}

/** Where the forecaster's training data came from. */
export interface TrainingDataInfo {
  cities: string[];
  date_range: { start: string; end: string } | null;
  hours: number;
  rows: number;
}

/** 'open-meteo-historical' when trained on real data; 'synthetic' in fallback mode. */
export type ModelDataSource = 'open-meteo-historical' | 'synthetic';

export interface MLExplainability {
  model_name: string;
  algorithm: string;
  data_source: ModelDataSource;
  r2_score: number;
  mae_ugm3: number;
  rmse_ugm3: number;
  training_samples: number;
  test_samples: number;
  feature_importances: Array<{ feature: string; importance_pct: number }>;
  equations: {
    dispersion: string;
    indoor_ode: string;
  };
  training_data: TrainingDataInfo;
  /** Short description of the evaluation method and its caveats. */
  evaluation: string;
  /** Persistence baseline (forecast = current reading) on the same test samples. */
  baseline: ErrorMetrics;
  /** 1 − MAE_model / MAE_persistence. */
  skill_vs_persistence: number;
  mae_by_horizon: HorizonError[];
  benchmark: BenchmarkSummary | null;
}

export interface CitySearchResult {
  name: string;
  country: string;
  region: string;
  lat: number;
  lon: number;
  preset: boolean;
}

/** Language the assistant and the daily briefing answer in. */
export type AnswerLanguage = 'en' | 'hi';

export type RiskLevel = 'low' | 'moderate' | 'high' | 'severe';

export interface BriefingAction {
  title: string;
  when: string;
  why: string;
  impact: string;
}

/** `POST /api/briefing` response. */
export interface DailyBriefing {
  generated_by: 'gemini' | 'local';
  engine: string;
  language: AnswerLanguage;
  headline: string;
  summary: string;
  risk_level: RiskLevel;
  actions: BriefingAction[];
}

export interface CityComparison {
  name: string;
  country: string;
  us_aqi: number;
  category: string;
  pm25: number;
  data_source: string;
  safe_window: string;
  peak: { time_label: string; aqi: number };
}

/** `GET /api/compare` response; `cities` is sorted ascending by AQI. */
export interface CompareResponse {
  cities: CityComparison[];
  cleanest: string;
  most_polluted: string;
}

/** Allow-listed activity ids accepted by `POST /api/plan`. */
export type PlanActivityId = 'school_run' | 'exercise' | 'errands' | 'ventilate' | 'cooking';

/** One activity in a plan request; `window` is an optional preferred clock window [start, end) in whole hours (end < start wraps midnight). */
export interface PlanActivityRequest {
  id: PlanActivityId;
  enabled?: boolean;
  window?: [number, number];
}

export interface PlannedActivity {
  id: PlanActivityId;
  label: string;
  start: string;
  end: string;
  day: 'today' | 'tomorrow';
  duration_min: number;
  forecast_aqi: number;
  forecast_pm25: number;
  aqi_category: string;
  dose_ug: number;
  worst_time: string;
  worst_dose_ug: number;
  dose_saved_pct: number;
  overlaps: boolean;
  tip: string;
}

export interface PlanTimelineHour {
  hour: number;
  time_label: string;
  aqi: number;
  aqi_category: string;
  activity_ids: PlanActivityId[];
}

export interface PlanAssumption {
  label: string;
  value: string;
  status: 'Sourced' | 'Modelled' | 'Assumption';
}

/** `POST /api/plan` response: activities are in chronological order. */
export interface DayPlan {
  city: string;
  data_source: string;
  sensitive_household: boolean;
  activities: PlannedActivity[];
  total_dose_ug: number;
  total_worst_dose_ug: number;
  total_dose_saved_pct: number;
  timeline: PlanTimelineHour[];
  assumptions: PlanAssumption[];
}
