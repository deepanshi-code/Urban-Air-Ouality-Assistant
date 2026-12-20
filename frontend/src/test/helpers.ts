import { expect, vi } from 'vitest';
import { axe } from 'vitest-axe';
import type {
  AirQualityData,
  CompareResponse,
  DailyBriefing,
  ForecastPoint,
  HealthStatus,
  HouseholdProfile,
  MLExplainability,
  RecommendationsResponse,
  TrackerState,
  WhatIfResult,
} from '../types/air';
import type { SpeechRecognitionConstructor, SpeechRecognitionLike, SpeechWindow } from '../types/speech';

/** Runs axe on a rendered fragment. Page-level / layout-dependent rules are disabled for jsdom. */
export async function expectNoA11yViolations(container: Element): Promise<void> {
  const results = await axe(container, {
    rules: {
      region: { enabled: false },
      'color-contrast': { enabled: false },
    },
  });
  expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length} nodes)`)).toEqual([]);
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

export type RouteHandler = (init: RequestInit | undefined, url: URL) => Response | Promise<Response>;

/**
 * Stubs global fetch with a tiny router keyed by "METHOD /path".
 * Unknown routes return a 404 error envelope so tests fail loudly.
 */
export function mockFetch(routes: Record<string, RouteHandler | unknown>) {
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), 'http://localhost');
    const key = `${init?.method ?? 'GET'} ${url.pathname}`;
    if (!(key in routes)) {
      return jsonResponse({ error: { code: 'not_found', message: `No mock for ${key}` } }, 404);
    }
    const route = routes[key];
    return typeof route === 'function' ? (route as RouteHandler)(init, url) : jsonResponse(route);
  });
  vi.stubGlobal('fetch', fn);
  return fn;
}

export function requestBody(fn: ReturnType<typeof mockFetch>, callIndex: number): unknown {
  const init = fn.mock.calls[callIndex][1];
  return JSON.parse(String(init?.body));
}

export function requestHeaders(fn: ReturnType<typeof mockFetch>, callIndex: number): Record<string, string> {
  return (fn.mock.calls[callIndex][1]?.headers ?? {}) as Record<string, string>;
}

const trajectory: ForecastPoint[] = Array.from({ length: 6 }, (_, i) => ({
  offset_hour: i,
  hour: (18 + i) % 24,
  time_label: `${(18 + i) % 24}:00`,
  pm25: 80 + i * 20,
  aqi: [120, 160, 210, 180, 90, 60][i],
  wind_kmh: 4 + i,
  humidity_pct: 70,
  is_ventilation_safe: i >= 4,
}));

export const airDataFixture: AirQualityData = {
  location: {
    name: 'New Delhi',
    country: 'India',
    lat: 28.61,
    lon: 77.2,
    winter_context: 'Stubble burning and inversions trap smog.',
  },
  updated_at: '2026-11-28 09:00',
  data_source: 'open-meteo-live',
  current: {
    us_aqi: 212,
    pm25: 145,
    pm10: 230,
    no2: 60,
    o3: 20,
    so2: 10,
    co: 900,
    dominant_pollutant: 'PM2.5',
    cigarette_equivalent_per_day: 6.6,
    who_pm25_multiple: 9.7,
    category: 'Very Unhealthy',
    tone: 'rose',
    hex: '#DC2626',
    summary: 'Everyone should limit outdoor exertion.',
    mask_advice: 'N95 outdoors',
  },
  weather: { temperature_c: 14, humidity_pct: 72, wind_speed_kmh: 5 },
  pollutants: [
    { key: 'pm25', name: 'PM2.5', value: 145, unit: 'µg/m³', who_limit: 15, who_multiple: 9.7, role: 'Fine particles.' },
    { key: 'o3', name: 'Ozone', value: 20, unit: 'µg/m³', who_limit: 100, who_multiple: 0.2, role: 'Photochemical.' },
  ],
  ml_forecast: {
    inversion_risk_score: 78,
    inversion_level: 'High',
    safe_ventilation_window: { start_label: '22:00', end_label: '23:00', avg_pm25: 90, avg_aqi: 75 },
    peak_smog: { time_label: '20:00', aqi: 210, pm25: 120 },
    cleanest_hour: { time_label: '23:00', aqi: 60, pm25: 40 },
    trajectory,
  },
};

export const profileFixture: HouseholdProfile = {
  household_name: 'Test Family',
  household_size: 3,
  has_children: true,
  has_elderly: false,
  has_asthma: false,
  commute_mode: 'metro',
  cooking_fuel: 'gas',
  has_purifier: false,
  home_type: 'apartment',
  budget_tier: 'moderate',
};

export const trackerFixture: TrackerState = {
  today_completed_ids: [],
  total_actions_completed: 2,
  total_co2_saved_kg: 3.5,
  total_pm25_avoided_ugm3: 40,
  streak_days: 2,
  recent_logs: [],
};

export const recsFixture: RecommendationsResponse = {
  city: 'New Delhi',
  aqi: 212,
  summary_metrics: { potential_co2_saved_kg_week: 10, potential_monthly_savings_usd: 12, recommended_count: 1 },
  recommendations: [
    {
      id: 'hepa',
      category: 'Indoor Air Quality Hack',
      title: 'Run a HEPA purifier in the bedroom',
      short_label: 'Bedroom HEPA',
      priority_score: 90,
      effort: 'Low',
      pm25_drop_ugm3: 60,
      lung_dose_drop_pct: 40,
      co2_saved_kg_week: 0,
      monthly_savings_usd: 0,
      why_it_works: 'Filters fine particles.',
      direct_impact_summary: 'Cuts night-time dose by 40%.',
      steps: ['Close windows', 'Run on high'],
    },
  ],
};

export const mlFixture: MLExplainability = {
  model_name: 'Smog GBR',
  algorithm: 'Gradient Boosting',
  r2_score: 0.91,
  mae_ugm3: 8.2,
  rmse_ugm3: 11.4,
  training_samples: 12000,
  feature_importances: [
    { feature: 'Wind speed', importance_pct: 35 },
    { feature: 'Humidity', importance_pct: 20 },
  ],
  equations: { dispersion: 'C = Q / (u * H)', indoor_ode: 'dC/dt = ...' },
  data_source: 'open-meteo-historical',
  test_samples: 6000,
  training_data: {
    cities: ['New Delhi', 'London'],
    date_range: { start: '2026-09-02', end: '2026-11-30' },
    hours: 2160,
    rows: 4320,
  },
  evaluation: 'Time-based hold-out on the last 14 days.',
  baseline: { mae_ugm3: 11.0, rmse_ugm3: 15.0, r2_score: 0.42 },
  skill_vs_persistence: 0.2545,
  mae_by_horizon: [
    { horizon_h: 1, model_mae_ugm3: 5.1, persistence_mae_ugm3: 3.2 },
    { horizon_h: 24, model_mae_ugm3: 9.4, persistence_mae_ugm3: 12.6 },
  ],
  benchmark: {
    methods: [
      { key: 'model', label: 'Model (blended with persistence, served)', mae_ugm3: 8.2, rmse_ugm3: 11.4, r2_score: 0.91, bias_ugm3: -1.36, aqi_category_accuracy: 0.628 },
      { key: 'persistence', label: 'Persistence', mae_ugm3: 11.0, rmse_ugm3: 15.0, r2_score: 0.42, bias_ugm3: 0.04, aqi_category_accuracy: 0.5435 },
      { key: 'seasonal_naive', label: 'Seasonal naive (24 h earlier)', mae_ugm3: 10.5, rmse_ugm3: 14.0, r2_score: 0.5, bias_ugm3: 2.5, aqi_category_accuracy: 0.541 },
    ],
    horizons: [
      { horizon_h: 1, blend_weight: 0.25, model_mae_ugm3: 3.0, persistence_mae_ugm3: 3.2, best_baseline: 'Persistence', best_baseline_mae_ugm3: 3.2, skill_vs_persistence: 0.0625, skill_vs_best_baseline: 0.0625 },
      { horizon_h: 24, blend_weight: 0.7, model_mae_ugm3: 9.4, persistence_mae_ugm3: 12.6, best_baseline: 'Seasonal naive (24 h earlier)', best_baseline_mae_ugm3: 9.0, skill_vs_persistence: 0.254, skill_vs_best_baseline: -0.0444 },
    ],
    best_baseline: 'Seasonal naive (24 h earlier)',
    skill_vs_best_baseline: 0.219,
    blend_note: 'Served forecast = w_k × gradient boosting + (1 − w_k) × persistence.',
    protocol: 'Train, validation, then a single test window.',
  },
};

export const healthFixture: HealthStatus = {
  status: 'ok',
  service: 'uaqa',
  version: '2.0.0',
  ml_model_ready: true,
  ml_r2: 0.91,
  genai: { enabled: true, model: 'gemini-2.5-flash' },
};

export const whatIfFixture: WhatIfResult = {
  avg_outdoor_pm25: 140,
  baseline_avg_indoor_pm25: 90,
  scenario_avg_indoor_pm25: 30,
  baseline_daily_dose_ug: 1200,
  scenario_daily_dose_ug: 500,
  lung_dose_reduction_pct: 58,
  baseline_cigarette_equiv: 4,
  scenario_cigarette_equiv: 1.6,
  weekly_co2_saved_kg: 7,
  annual_trees_equivalent: 16,
  estimated_monthly_savings_usd: 9,
  choice_explanations: [{ choice: 'HEPA 13', impact: 'Removes 99% of PM2.5' }],
  hourly_comparison: [
    { time_label: '18:00', outdoor_pm25: 150, baseline_indoor_pm25: 95, optimized_indoor_pm25: 30, is_ventilation_safe: false },
    { time_label: '19:00', outdoor_pm25: 170, baseline_indoor_pm25: 100, optimized_indoor_pm25: 32, is_ventilation_safe: false },
    { time_label: '20:00', outdoor_pm25: 90, baseline_indoor_pm25: 70, optimized_indoor_pm25: 25, is_ventilation_safe: true },
  ],
};

/** Controllable stand-in for a Web Speech API recognition instance. */
export class FakeRecognition implements SpeechRecognitionLike {
  lang = '';
  continuous = true;
  interimResults = false;
  onresult: SpeechRecognitionLike['onresult'] = null;
  onerror: SpeechRecognitionLike['onerror'] = null;
  onend: SpeechRecognitionLike['onend'] = null;
  start = vi.fn();
  stop = vi.fn(() => this.onend?.());
  abort = vi.fn(() => this.onend?.());

  emitResult(chunks: string[]): void {
    const results = chunks.map((transcript) => Object.assign([{ transcript }], { isFinal: true }));
    this.onresult?.({ results });
  }

  emitError(error: string): void {
    this.onerror?.({ error });
    this.onend?.();
  }
}

/**
 * Installs a fake `webkitSpeechRecognition` (or the unprefixed name) on window.
 * `setup.ts` removes it after each test.
 */
export function installSpeechMock(name: 'webkitSpeechRecognition' | 'SpeechRecognition' = 'webkitSpeechRecognition') {
  const instances: FakeRecognition[] = [];
  const Ctor = vi.fn(function (this: unknown) {
    const instance = new FakeRecognition();
    instances.push(instance);
    return instance;
  }) as unknown as SpeechRecognitionConstructor;
  (window as unknown as SpeechWindow)[name] = Ctor;
  return {
    Ctor,
    instances,
    last: (): FakeRecognition => {
      const instance = instances[instances.length - 1];
      if (!instance) throw new Error('No recognition instance was created');
      return instance;
    },
  };
}

export const briefingFixture: DailyBriefing = {
  generated_by: 'gemini',
  engine: 'gemini-2.5-flash',
  language: 'en',
  headline: 'Keep windows shut until 22:00',
  summary: 'Smog peaks at 20:00; ventilate briefly after 22:00.',
  risk_level: 'high',
  actions: [
    { title: 'Seal the bedroom', when: '18:00–22:00', why: 'Peak inversion traps PM2.5.', impact: '−40% night dose' },
    { title: 'Ventilate briefly', when: '22:00–23:00', why: 'Cleanest forecast hour.', impact: 'Flushes CO₂' },
    { title: 'N95 for the commute', when: '08:30', why: 'AQI stays above 200.', impact: '−90% inhaled PM2.5' },
  ],
};

export const compareFixture: CompareResponse = {
  cities: [
    { name: 'London', country: 'United Kingdom', us_aqi: 42, category: 'Good', pm25: 9, data_source: 'open-meteo-live', safe_window: '13:00–16:00', peak: { time_label: '08:00', aqi: 60 } },
    { name: 'New Delhi', country: 'India', us_aqi: 212, category: 'Very Unhealthy', pm25: 145, data_source: 'open-meteo-live', safe_window: '22:00–23:00', peak: { time_label: '20:00', aqi: 260 } },
    { name: 'Lahore', country: 'Pakistan', us_aqi: 320, category: 'Hazardous', pm25: 260, data_source: 'model', safe_window: '14:00–15:00', peak: { time_label: '21:00', aqi: 380 } },
  ],
  cleanest: 'London',
  most_polluted: 'Lahore',
};
