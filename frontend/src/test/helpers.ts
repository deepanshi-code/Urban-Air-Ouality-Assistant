import { expect, vi } from 'vitest';
import { axe } from 'vitest-axe';
import type {
  AirQualityData,
  ForecastPoint,
  HealthStatus,
  HouseholdProfile,
  MLExplainability,
  RecommendationsResponse,
  TrackerState,
  WhatIfResult,
} from '../types/air';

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
