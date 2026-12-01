import { useCallback } from 'react';
import type { AirQualityData, AnswerLanguage, DailyBriefing, HouseholdProfile } from '../types/air';
import { api } from '../utils/api';
import { useApiResource, type ApiResource } from './useApiResource';

/** AI daily briefing for the city, household and language; refetches when any of them changes. */
export function useBriefing(
  location: AirQualityData['location'],
  profile: HouseholdProfile,
  language: AnswerLanguage,
): ApiResource<DailyBriefing> {
  const { name, lat, lon, country } = location;
  const fetcher = useCallback(
    (signal: AbortSignal) =>
      api.getBriefing({ location: { city: name, lat, lon, country }, profile, language }, signal),
    [name, lat, lon, country, profile, language],
  );
  return useApiResource(fetcher, 'Could not prepare today’s briefing.');
}
