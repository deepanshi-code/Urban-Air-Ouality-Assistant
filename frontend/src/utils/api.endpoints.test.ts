import { describe, expect, it } from 'vitest';
import { api, toLocationPayload } from './api';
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

const location = toLocationPayload(airDataFixture.location);

describe('briefing and compare clients', () => {
  it('posts the briefing request with location, profile and language', async () => {
    const fetchMock = mockFetch({ 'POST /api/briefing': briefingFixture });
    const controller = new AbortController();

    const res = await api.getBriefing({ location, profile: profileFixture, language: 'hi' }, controller.signal);

    expect(res).toEqual(briefingFixture);
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/briefing');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('POST');
    expect(fetchMock.mock.calls[0][1]?.signal).toBe(controller.signal);
    expect(requestBody(fetchMock, 0)).toEqual({ location, profile: profileFixture, language: 'hi' });
    expect(requestHeaders(fetchMock, 0)['X-Client-Id']).toBeTruthy();
    expect(requestHeaders(fetchMock, 0)['Content-Type']).toBe('application/json');
  });

  it('throws ApiError for briefing failures', async () => {
    mockFetch({
      'POST /api/briefing': () => jsonResponse({ error: { code: 'validation_error', message: 'Bad language' } }, 422),
    });
    await expect(api.getBriefing({ location, profile: profileFixture, language: 'en' })).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      code: 'validation_error',
      message: 'Bad language',
    });
  });

  it('requests the default comparison without a query string', async () => {
    const fetchMock = mockFetch({ 'GET /api/compare': compareFixture });
    expect(await api.compareCities()).toEqual(compareFixture);
    expect(String(fetchMock.mock.calls[0][0])).toBe('/api/compare');
    expect(fetchMock.mock.calls[0][1]?.method).toBe('GET');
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

  it('includes language in the chat body only when provided', async () => {
    const reply = { engine: 'x', headline: 'h', reply: 'r', impact_cards: [], suggested_followups: [] };
    const fetchMock = mockFetch({ 'POST /api/chat': reply });
    await api.sendChat({ message: 'hi', location, profile: profileFixture, history: [], language: 'hi' });
    await api.sendChat({ message: 'hi', location, profile: profileFixture, history: [] });
    expect((requestBody(fetchMock, 0) as { language?: string }).language).toBe('hi');
    expect(requestBody(fetchMock, 1)).not.toHaveProperty('language');
  });
});
