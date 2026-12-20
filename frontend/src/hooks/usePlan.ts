import { useCallback, useMemo } from 'react';
import type { AirQualityData, DayPlan, HouseholdProfile, PlanActivityRequest } from '../types/air';
import { api } from '../utils/api';
import { useApiResource, type ApiResource } from './useApiResource';

/**
 * Hour-by-hour day plan for the city, household and selected activities. Refetches when any of
 * them changes; the previous request is aborted so a stale plan never lands.
 */
export function usePlan(
  location: AirQualityData['location'],
  profile: HouseholdProfile,
  activities: ReadonlyArray<PlanActivityRequest>,
): ApiResource<DayPlan> {
  const { name, lat, lon, country } = location;
  // Compare activities by value so a re-created but identical array does not trigger a refetch.
  const activitiesKey = JSON.stringify(activities);
  const stableActivities = useMemo(() => JSON.parse(activitiesKey) as PlanActivityRequest[], [activitiesKey]);
  const fetcher = useCallback(
    (signal: AbortSignal) =>
      api.getPlan({ location: { city: name, lat, lon, country }, profile, activities: stableActivities }, signal),
    [name, lat, lon, country, profile, stableActivities],
  );
  return useApiResource(fetcher, 'Could not plan your day.');
}
