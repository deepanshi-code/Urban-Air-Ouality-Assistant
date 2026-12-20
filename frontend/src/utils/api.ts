import { LIMITS, type ReportType, type Severity } from '../constants';
import type {
  AirQualityData,
  AnswerLanguage,
  ChatResponse,
  ChatTurn,
  CitySearchResult,
  CommunityReport,
  CompareResponse,
  DailyBriefing,
  DayPlan,
  HealthStatus,
  HouseholdProfile,
  LocationPayload,
  MLExplainability,
  PlanActivityRequest,
  RecommendationsResponse,
  TrackerState,
  WhatIfChoices,
  WhatIfResult,
} from '../types/air';
import { getClientId } from './clientId';

/** Error thrown for any non-2xx response, parsed from `{error: {code, message}}`. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
  }
}

interface ErrorEnvelope {
  error: { code: string; message: string };
}

function isErrorEnvelope(value: unknown): value is ErrorEnvelope {
  if (typeof value !== 'object' || value === null || !('error' in value)) return false;
  const inner = (value as { error: unknown }).error;
  return (
    typeof inner === 'object' &&
    inner !== null &&
    typeof (inner as { code?: unknown }).code === 'string' &&
    typeof (inner as { message?: unknown }).message === 'string'
  );
}

async function toApiError(res: Response): Promise<ApiError> {
  try {
    const body: unknown = await res.json();
    if (isErrorEnvelope(body)) {
      return new ApiError(res.status, body.error.code, body.error.message);
    }
  } catch {
    // Body was empty or not JSON — fall through to a generic error.
  }
  return new ApiError(res.status, 'http_error', `Request failed with status ${res.status}`);
}

interface RequestOptions {
  method?: 'GET' | 'POST';
  body?: unknown;
  signal?: AbortSignal;
}

export async function jsonRequest<T>(url: string, options: RequestOptions = {}): Promise<T> {
  const headers: Record<string, string> = {
    Accept: 'application/json',
    'X-Client-Id': getClientId(),
  };
  const init: RequestInit = { method: options.method ?? 'GET', headers, signal: options.signal };
  if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.body);
  }

  const res = await fetch(url, init);
  if (!res.ok) throw await toApiError(res);
  return (await res.json()) as T;
}

export function isAbortError(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError';
}

/** Human-friendly message for any thrown value; safe to render in the UI. */
export function describeError(err: unknown, fallback = 'Something went wrong. Please try again.'): string {
  if (err instanceof ApiError) {
    if (err.status === 429) return 'Too many requests — please wait a moment and try again.';
    if (err.status === 413) return 'That request was too large. Please shorten it and try again.';
    if (err.status >= 500) return 'The server ran into a problem. Please try again shortly.';
    return err.message || fallback;
  }
  if (err instanceof TypeError) {
    return 'Unable to reach the server. Check your connection and try again.';
  }
  return fallback;
}

/** Minimal location reference the server needs — never the full air-quality payload. */
export function toLocationPayload(location: AirQualityData['location']): LocationPayload {
  return {
    city: location.name,
    lat: location.lat,
    lon: location.lon,
    country: location.country,
  };
}

/** Last N turns, each truncated, as the chat endpoint expects. */
export function buildChatHistory(turns: ReadonlyArray<ChatTurn>): ChatTurn[] {
  return turns.slice(-LIMITS.chatHistoryTurns).map((t) => ({
    role: t.role,
    content: t.content.slice(0, LIMITS.chatHistoryContent),
  }));
}

export function normaliseChatMessage(raw: string): string {
  return raw.trim().slice(0, LIMITS.chatMessage);
}

export interface NewCommunityReport {
  city: string;
  neighborhood: string;
  report_type: ReportType;
  severity: Severity;
  description: string;
  author: string;
}

export interface TrackerTogglePayload {
  action_id: string;
  title: string;
  category: string;
  city: string;
  pm25_saved_ugm3: number;
  co2_saved_kg: number;
}

export const api = {
  getHealth: (signal?: AbortSignal) => jsonRequest<HealthStatus>('/api/health', { signal }),

  searchCities: (q: string, signal?: AbortSignal) =>
    jsonRequest<{ cities: CitySearchResult[]; presets: string[] }>(
      `/api/cities/search?q=${encodeURIComponent(q)}`,
      { signal },
    ),

  getAirQuality: (params: LocationPayload, signal?: AbortSignal) => {
    const qs = new URLSearchParams();
    if (params.city) qs.set('city', params.city);
    if (params.country) qs.set('country', params.country);
    if (params.lat !== undefined) qs.set('lat', String(params.lat));
    if (params.lon !== undefined) qs.set('lon', String(params.lon));
    return jsonRequest<AirQualityData>(`/api/air-quality?${qs.toString()}`, { signal });
  },

  getRecommendations: (location: LocationPayload, profile: HouseholdProfile, signal?: AbortSignal) =>
    jsonRequest<RecommendationsResponse>('/api/recommendations', {
      method: 'POST',
      body: { location, profile },
      signal,
    }),

  runWhatIf: (location: LocationPayload, choices: WhatIfChoices, signal?: AbortSignal) =>
    jsonRequest<WhatIfResult>('/api/what-if', {
      method: 'POST',
      body: { location, choices },
      signal,
    }),

  sendChat: (
    payload: {
      message: string;
      location: LocationPayload;
      profile: HouseholdProfile;
      history: ReadonlyArray<ChatTurn>;
      language?: AnswerLanguage;
    },
    signal?: AbortSignal,
  ) =>
    jsonRequest<ChatResponse>('/api/chat', {
      method: 'POST',
      body: {
        message: normaliseChatMessage(payload.message),
        location: payload.location,
        profile: payload.profile,
        history: buildChatHistory(payload.history),
        ...(payload.language ? { language: payload.language } : {}),
      },
      signal,
    }),

  getBriefing: (
    payload: { location: LocationPayload; profile: HouseholdProfile; language: AnswerLanguage },
    signal?: AbortSignal,
  ) => jsonRequest<DailyBriefing>('/api/briefing', { method: 'POST', body: payload, signal }),

  getPlan: (
    payload: { location: LocationPayload; profile: HouseholdProfile; activities: ReadonlyArray<PlanActivityRequest> },
    signal?: AbortSignal,
  ) => jsonRequest<DayPlan>('/api/plan', { method: 'POST', body: payload, signal }),

  compareCities: (cities: ReadonlyArray<string> = [], signal?: AbortSignal) => {
    const names = cities.map((c) => c.trim()).filter(Boolean);
    const qs = names.length ? `?cities=${encodeURIComponent(names.join(','))}` : '';
    return jsonRequest<CompareResponse>(`/api/compare${qs}`, { signal });
  },

  getProfile: () => jsonRequest<HouseholdProfile>('/api/profile'),

  saveProfile: (profile: HouseholdProfile) =>
    jsonRequest<HouseholdProfile>('/api/profile', { method: 'POST', body: profile }),

  getTracker: () => jsonRequest<TrackerState>('/api/tracker'),

  toggleAction: (payload: TrackerTogglePayload) =>
    jsonRequest<TrackerState>('/api/tracker', { method: 'POST', body: payload }),

  getCommunityReports: (city: string, signal?: AbortSignal) =>
    jsonRequest<{ reports: CommunityReport[] }>(
      `/api/community/reports?city=${encodeURIComponent(city)}`,
      { signal },
    ),

  addCommunityReport: (payload: NewCommunityReport) =>
    jsonRequest<{ reports: CommunityReport[] }>('/api/community/reports', {
      method: 'POST',
      body: payload,
    }),

  upvoteReport: (report_id: number, city: string) =>
    jsonRequest<{ reports: CommunityReport[] }>('/api/community/reports', {
      method: 'POST',
      body: { action: 'upvote', report_id, city },
    }),

  getMLExplainability: () => jsonRequest<MLExplainability>('/api/ml/explain'),
};
