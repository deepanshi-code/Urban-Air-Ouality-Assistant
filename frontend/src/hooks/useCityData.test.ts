import { describe, expect, it } from 'vitest';
import { act, renderHook, waitFor } from '@testing-library/react';
import { useCityData } from './useCityData';
import type { AirQualityData } from '../types/air';
import {
  airDataFixture,
  jsonResponse,
  mockFetch,
  profileFixture,
  recsFixture,
  requestBody,
  type RouteHandler,
} from '../test/helpers';

const lahore: AirQualityData = {
  ...airDataFixture,
  location: { ...airDataFixture.location, name: 'Lahore', country: 'Pakistan', lat: 31.5, lon: 74.3 },
};

const report = {
  id: 7,
  city: 'New Delhi',
  neighborhood: 'Ring Road',
  report_type: 'Traffic Bottleneck',
  severity: 'High',
  description: 'Jam',
  author: 'A',
  upvotes: 0,
  created_at: '09:00',
};

/** Air-quality route whose response waits until the test releases it, honouring abort signals. */
function deferredAirQuality() {
  const pending: Array<{ city: string; release: () => void; signal?: AbortSignal | null }> = [];
  const handler: RouteHandler = (init, url) =>
    new Promise<Response>((resolve, reject) => {
      const city = url.searchParams.get('city') ?? '';
      const signal = init?.signal;
      signal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
      pending.push({ city, signal, release: () => resolve(jsonResponse(city === 'Lahore' ? lahore : airDataFixture)) });
    });
  return { handler, pending };
}

function baseRoutes(extra: Record<string, unknown> = {}) {
  return {
    'GET /api/air-quality': airDataFixture,
    'POST /api/recommendations': recsFixture,
    'GET /api/community/reports': { reports: [report] },
    ...extra,
  };
}

describe('useCityData', () => {
  it('loads air quality, then recommendations and reports for the resolved location', async () => {
    const fetchMock = mockFetch(baseRoutes());
    const { result } = renderHook(() => useCityData(profileFixture));
    expect(result.current.loading).toBe(true);

    await act(() => result.current.loadCity({ city: 'New Delhi' }));

    expect(result.current.loading).toBe(false);
    expect(result.current.airData?.location.name).toBe('New Delhi');
    expect(result.current.recs).toEqual(recsFixture);
    expect(result.current.reports).toEqual([report]);
    const recIdx = fetchMock.mock.calls.findIndex(([u]) => String(u) === '/api/recommendations');
    expect(requestBody(fetchMock, recIdx)).toEqual({
      location: { city: 'New Delhi', lat: 28.61, lon: 77.2, country: 'India' },
      profile: profileFixture,
    });
  });

  it('aborts the previous city when a new one is selected so stale data never lands', async () => {
    const aq = deferredAirQuality();
    mockFetch(baseRoutes({ 'GET /api/air-quality': aq.handler }));
    const { result } = renderHook(() => useCityData(profileFixture));

    let first!: Promise<void>;
    let second!: Promise<void>;
    act(() => {
      first = result.current.loadCity({ city: 'New Delhi' });
    });
    act(() => {
      second = result.current.loadCity({ city: 'Lahore' });
    });

    await waitFor(() => expect(aq.pending).toHaveLength(2));
    expect(aq.pending[0].signal?.aborted).toBe(true);
    expect(aq.pending[1].signal?.aborted).toBe(false);

    aq.pending[1].release();
    await act(() => Promise.all([first, second]).then(() => undefined));

    expect(result.current.airData?.location.name).toBe('Lahore');
    expect(result.current.error).toBeNull();
    expect(result.current.loading).toBe(false);
  });

  it('surfaces a friendly error and recovers on retry with the same parameters', async () => {
    let fail = true;
    const fetchMock = mockFetch(
      baseRoutes({
        'GET /api/air-quality': () =>
          fail ? jsonResponse({ error: { code: 'upstream', message: 'x' } }, 503) : jsonResponse(airDataFixture),
      }),
    );
    const { result } = renderHook(() => useCityData(profileFixture));

    await act(() => result.current.loadCity({ city: 'New Delhi', country: 'India' }));
    expect(result.current.error).toMatch(/server ran into a problem/i);
    expect(result.current.airData).toBeNull();

    fail = false;
    await act(() => result.current.retry());
    expect(result.current.error).toBeNull();
    expect(result.current.airData?.location.name).toBe('New Delhi');
    const urls = fetchMock.mock.calls.map(([u]) => String(u)).filter((u) => u.startsWith('/api/air-quality'));
    expect(urls).toEqual(['/api/air-quality?city=New+Delhi&country=India', '/api/air-quality?city=New+Delhi&country=India']);
  });

  it('retry is a no-op before any city was requested', async () => {
    const fetchMock = mockFetch({});
    const { result } = renderHook(() => useCityData(profileFixture));
    await act(() => result.current.retry());
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it('refreshes recommendations for a new profile and reports failures', async () => {
    let recsOk = true;
    const fetchMock = mockFetch(
      baseRoutes({ 'POST /api/recommendations': () => (recsOk ? jsonResponse(recsFixture) : jsonResponse({}, 500)) }),
    );
    const { result } = renderHook(() => useCityData(profileFixture));

    await act(() => result.current.refreshRecommendations(profileFixture));
    expect(fetchMock).not.toHaveBeenCalled(); // nothing loaded yet

    await act(() => result.current.loadCity({ city: 'New Delhi' }));
    const next = { ...profileFixture, has_asthma: true };
    await act(() => result.current.refreshRecommendations(next));
    expect((requestBody(fetchMock, fetchMock.mock.calls.length - 1) as { profile: unknown }).profile).toEqual(next);

    recsOk = false;
    await act(() => result.current.refreshRecommendations(next));
    expect(result.current.error).toMatch(/server ran into a problem/i);

    act(() => result.current.setError(null));
    expect(result.current.error).toBeNull();
  });

  it('adds and upvotes reports for the loaded city', async () => {
    const updated = { reports: [{ ...report, upvotes: 1 }] };
    const fetchMock = mockFetch(baseRoutes({ 'POST /api/community/reports': updated }));
    const { result } = renderHook(() => useCityData(profileFixture));

    await act(() => result.current.upvoteReport(7));
    expect(fetchMock).not.toHaveBeenCalled(); // no city yet

    await act(() => result.current.loadCity({ city: 'New Delhi' }));
    await act(() => result.current.upvoteReport(7));
    expect(requestBody(fetchMock, fetchMock.mock.calls.length - 1)).toEqual({
      action: 'upvote',
      report_id: 7,
      city: 'New Delhi',
    });
    expect(result.current.reports[0].upvotes).toBe(1);

    await act(() =>
      result.current.addReport({
        city: 'New Delhi',
        neighborhood: 'X',
        report_type: 'Construction Dust',
        severity: 'Low',
        description: 'Y',
        author: 'Z',
      }),
    );
    expect(result.current.reports).toEqual(updated.reports);
  });

  it('aborts in-flight requests on unmount', async () => {
    const aq = deferredAirQuality();
    mockFetch(baseRoutes({ 'GET /api/air-quality': aq.handler }));
    const { result, unmount } = renderHook(() => useCityData(profileFixture));
    act(() => {
      void result.current.loadCity({ city: 'New Delhi' });
    });
    await waitFor(() => expect(aq.pending).toHaveLength(1));
    unmount();
    expect(aq.pending[0].signal?.aborted).toBe(true);
  });
});
