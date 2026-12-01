import { describe, expect, it, vi } from 'vitest';
import { ApiError, api, buildChatHistory, describeError, toLocationPayload } from './api';
import { CLIENT_ID_STORAGE_KEY, LIMITS } from '../constants';
import { resetClientIdCache } from './clientId';
import {
  airDataFixture,
  briefingFixture,
  compareFixture,
  jsonResponse,
  mockFetch,
  profileFixture,
  requestBody,
  requestHeaders,
} from '../test/helpers';

const UUID_V4 = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const location = toLocationPayload(airDataFixture.location);

describe('client id header', () => {
  it('sends a v4 X-Client-Id and persists it to localStorage', async () => {
    const fetchMock = mockFetch({ 'GET /api/profile': profileFixture });

    await api.getProfile();

    const id = requestHeaders(fetchMock, 0)['X-Client-Id'];
    expect(id).toMatch(UUID_V4);
    expect(window.localStorage.getItem(CLIENT_ID_STORAGE_KEY)).toBe(id);
  });

  it('reuses the stored id across requests and reloads', async () => {
    const stored = '3f2504e0-4f89-41d3-9a0c-0305e82c3301';
    window.localStorage.setItem(CLIENT_ID_STORAGE_KEY, stored);
    const fetchMock = mockFetch({ 'GET /api/tracker': {}, 'GET /api/profile': profileFixture });

    await api.getTracker();
    resetClientIdCache(); // simulate a page reload
    await api.getProfile();

    expect(requestHeaders(fetchMock, 0)['X-Client-Id']).toBe(stored);
    expect(requestHeaders(fetchMock, 1)['X-Client-Id']).toBe(stored);
  });

  it('falls back to a stable in-memory id when storage is unavailable', async () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceeded');
    });
    const fetchMock = mockFetch({ 'GET /api/profile': profileFixture });

    await api.getProfile();
    await api.getProfile();

    const first = requestHeaders(fetchMock, 0)['X-Client-Id'];
    expect(first).toMatch(UUID_V4);
    expect(requestHeaders(fetchMock, 1)['X-Client-Id']).toBe(first);
  });
});

describe('request bodies', () => {
  it('builds a minimal location payload instead of the full air data', () => {
    expect(location).toEqual({ city: 'New Delhi', lat: 28.61, lon: 77.2, country: 'India' });
  });

  it('posts {location, profile} for recommendations', async () => {
    const fetchMock = mockFetch({ 'POST /api/recommendations': { recommendations: [] } });

    await api.getRecommendations(location, profileFixture);

    expect(requestBody(fetchMock, 0)).toEqual({ location, profile: profileFixture });
    expect(requestHeaders(fetchMock, 0)['Content-Type']).toBe('application/json');
  });

  it('posts {location, choices} for what-if', async () => {
    const fetchMock = mockFetch({ 'POST /api/what-if': {} });
    const choices = {
      cooking_fuel: 'gas',
      purifier_mode: 'none',
      window_habit: 'sealed_peak',
      mask_type: 'n95',
      commute_mode: 'metro',
      home_type: 'apartment' as const,
      outdoor_hours: 2,
    };

    await api.runWhatIf(location, choices);

    expect(requestBody(fetchMock, 0)).toEqual({ location, choices });
  });

  it('trims the chat message and sends at most 8 truncated history turns', async () => {
    const fetchMock = mockFetch({ 'POST /api/chat': { reply: 'ok' } });
    const history = Array.from({ length: 12 }, (_, i) => ({
      role: (i % 2 ? 'assistant' : 'user') as 'user' | 'assistant',
      content: `turn ${i} ${'x'.repeat(i === 11 ? 5000 : 0)}`,
    }));

    await api.sendChat({ message: `  ${'a'.repeat(1500)}  `, location, profile: profileFixture, history });

    const body = requestBody(fetchMock, 0) as {
      message: string;
      history: Array<{ role: string; content: string }>;
      location: unknown;
    };
    expect(body.message).toHaveLength(LIMITS.chatMessage);
    expect(body.location).toEqual(location);
    expect(body.history).toHaveLength(8);
    expect(body.history[0].content).toBe('turn 4 ');
    expect(body.history[7].content).toHaveLength(LIMITS.chatHistoryContent);
    expect(body).not.toHaveProperty('gemini_api_key');
    expect(body).not.toHaveProperty('air_data');
  });

  it('buildChatHistory keeps role and truncates content', () => {
    expect(buildChatHistory([{ role: 'user', content: 'hi' }])).toEqual([{ role: 'user', content: 'hi' }]);
  });

  it('url-encodes search queries and forwards the abort signal', async () => {
    const fetchMock = mockFetch({ 'GET /api/cities/search': { cities: [], presets: [] } });
    const controller = new AbortController();

    await api.searchCities('São Paulo & co', controller.signal);

    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/cities/search?q=S%C3%A3o%20Paulo%20%26%20co');
    expect(fetchMock.mock.calls[0][1]?.signal).toBe(controller.signal);
  });
});

describe('error handling', () => {
  it('parses the {error: {code, message}} envelope into an ApiError', async () => {
    mockFetch({
      'POST /api/community/reports': () =>
        jsonResponse({ error: { code: 'validation_error', message: 'Description is required.' } }, 422),
    });

    const err = await api
      .addCommunityReport({
        city: 'X',
        neighborhood: 'Y',
        report_type: 'Traffic Bottleneck',
        severity: 'High',
        description: '',
        author: '',
      })
      .catch((e: unknown) => e);

    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 422, code: 'validation_error', message: 'Description is required.' });
    expect(describeError(err)).toBe('Description is required.');
  });

  it('maps 429 to a friendly rate-limit message', async () => {
    mockFetch({
      'POST /api/chat': () => jsonResponse({ error: { code: 'rate_limited', message: 'slow down' } }, 429),
    });

    const err = await api
      .sendChat({ message: 'hi', location, profile: profileFixture, history: [] })
      .catch((e: unknown) => e);

    expect(err).toMatchObject({ status: 429, code: 'rate_limited' });
    expect(describeError(err)).toMatch(/too many requests.*wait a moment/i);
  });

  it('handles non-JSON error bodies and hides server internals on 5xx', async () => {
    mockFetch({ 'GET /api/health': () => new Response('<html>boom</html>', { status: 500 }) });

    const err = await api.getHealth().catch((e: unknown) => e);

    expect(err).toMatchObject({ status: 500, code: 'http_error' });
    expect(describeError(err)).toMatch(/server ran into a problem/i);
  });

  it('describes network failures and unknown values', () => {
    expect(describeError(new TypeError('Failed to fetch'))).toMatch(/unable to reach the server/i);
    expect(describeError('weird', 'Fallback')).toBe('Fallback');
    expect(describeError(new ApiError(413, 'too_large', 'x'))).toMatch(/too large/i);
  });
});

describe('new endpoint clients', () => {
  it('posts the briefing request with location, profile and language', async () => {
    const fetchMock = mockFetch({ 'POST /api/briefing': briefingFixture });
    const controller = new AbortController();

    const res = await api.getBriefing({ location, profile: profileFixture, language: 'hi' }, controller.signal);

    expect(res).toEqual(briefingFixture);
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/briefing');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
    expect(fetchMock.mock.calls[0][1]?.signal).toBe(controller.signal);
    expect(requestBody(fetchMock, 0)).toEqual({ location, profile: profileFixture, language: 'hi' });
    expect(requestHeaders(fetchMock, 0)['X-Client-Id']).toMatch(UUID_V4);
  });

  it('throws ApiError for briefing failures', async () => {
    mockFetch({ 'POST /api/briefing': () => jsonResponse({ error: { code: 'validation_error', message: 'Bad language' } }, 422) });
    await expect(api.getBriefing({ location, profile: profileFixture, language: 'en' })).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      message: 'Bad language',
    });
  });

  it('requests the default comparison without a query string', async () => {
    const fetchMock = mockFetch({ 'GET /api/compare': compareFixture });
    expect(await api.compareCities()).toEqual(compareFixture);
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/compare');
  });

  it('encodes an explicit, trimmed city list', async () => {
    const fetchMock = mockFetch({
      'GET /api/compare': (_init: RequestInit | undefined, url: URL) => {
        expect(url.searchParams.get('cities')).toBe('New Delhi,São Paulo');
        return jsonResponse(compareFixture);
      },
    });
    await api.compareCities([' New Delhi ', '', 'São Paulo']);
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/compare?cities=New%20Delhi%2CS%C3%A3o%20Paulo');
  });

  it('includes language in chat only when provided', async () => {
    const reply = { engine: 'x', headline: 'h', reply: 'r', impact_cards: [], suggested_followups: [] };
    const fetchMock = mockFetch({ 'POST /api/chat': reply });
    await api.sendChat({ message: 'hi', location, profile: profileFixture, history: [], language: 'hi' });
    await api.sendChat({ message: 'hi', location, profile: profileFixture, history: [] });
    expect((requestBody(fetchMock, 0) as { language?: string }).language).toBe('hi');
    expect(requestBody(fetchMock, 1)).not.toHaveProperty('language');
  });
});
