import { describe, expect, it } from 'vitest';
import { renderHook, waitFor } from '@testing-library/react';
import { usePlan } from './usePlan';
import type { AirQualityData, HouseholdProfile, PlanActivityRequest } from '../types/air';
import { airDataFixture, mockFetch, profileFixture, requestBody, requestHeaders } from '../test/helpers';
import { planFixture } from '../test/planFixture';

interface Props {
  location: AirQualityData['location'];
  profile: HouseholdProfile;
  activities: PlanActivityRequest[];
}

const exerciseOnly: PlanActivityRequest[] = [{ id: 'exercise', enabled: true }];

describe('usePlan', () => {
  it('posts location, profile and activities with the client id', async () => {
    const fetchMock = mockFetch({ 'POST /api/plan': planFixture });
    const { result } = renderHook(() => usePlan(airDataFixture.location, profileFixture, exerciseOnly));

    await waitFor(() => expect(result.current.data).toEqual(planFixture));
    expect(requestBody(fetchMock, 0)).toEqual({
      location: { city: 'New Delhi', lat: 28.61, lon: 77.2, country: 'India' },
      profile: profileFixture,
      activities: exerciseOnly,
    });
    expect(requestHeaders(fetchMock, 0)['X-Client-Id']).toMatch(/^[0-9a-f-]{36}$/);
  });

  it('does not refetch for an equal but re-created activities array', async () => {
    const fetchMock = mockFetch({ 'POST /api/plan': planFixture });
    const { result, rerender } = renderHook((props: Props) => usePlan(props.location, props.profile, props.activities), {
      initialProps: { location: airDataFixture.location, profile: profileFixture, activities: exerciseOnly },
    });
    await waitFor(() => expect(result.current.loading).toBe(false));

    rerender({ location: airDataFixture.location, profile: profileFixture, activities: [{ id: 'exercise', enabled: true }] });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    rerender({ location: airDataFixture.location, profile: profileFixture, activities: [{ id: 'exercise', enabled: false }] });
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
  });

  it('refetches for a new city and aborts the stale request', async () => {
    const signals: AbortSignal[] = [];
    mockFetch({
      'POST /api/plan': (init: RequestInit | undefined) => {
        if (init?.signal) signals.push(init.signal);
        return signals.length === 1
          ? new Promise<Response>(() => undefined)
          : new Response(JSON.stringify({ ...planFixture, city: 'Lahore' }), { headers: { 'Content-Type': 'application/json' } });
      },
    });
    const lahore = { ...airDataFixture.location, name: 'Lahore', lat: 31.5, lon: 74.3 };
    const { result, rerender } = renderHook((props: Props) => usePlan(props.location, props.profile, props.activities), {
      initialProps: { location: airDataFixture.location, profile: profileFixture, activities: exerciseOnly },
    });
    await waitFor(() => expect(signals).toHaveLength(1));

    rerender({ location: lahore, profile: profileFixture, activities: exerciseOnly });
    await waitFor(() => expect(result.current.data?.city).toBe('Lahore'));
    expect(signals[0].aborted).toBe(true);
  });
});
