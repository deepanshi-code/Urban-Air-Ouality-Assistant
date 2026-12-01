import { useCallback, useEffect, useRef, useState } from 'react';
import type {
  AirQualityData,
  CommunityReport,
  HouseholdProfile,
  LocationPayload,
  RecommendationsResponse,
} from '../types/air';
import { api, describeError, isAbortError, toLocationPayload, type NewCommunityReport } from '../utils/api';

export interface CityDataState {
  airData: AirQualityData | null;
  recs: RecommendationsResponse | null;
  reports: CommunityReport[];
  loading: boolean;
  error: string | null;
  /** Loads air quality, then recommendations and community reports, for a location. */
  loadCity: (params: LocationPayload) => Promise<void>;
  /** Re-runs the most recent `loadCity` call. */
  retry: () => Promise<void>;
  /** Re-fetches recommendations after a profile change; failures surface in `error`. */
  refreshRecommendations: (profile: HouseholdProfile) => Promise<void>;
  addReport: (payload: NewCommunityReport) => Promise<void>;
  upvoteReport: (reportId: number) => Promise<void>;
  setError: (message: string | null) => void;
}

/**
 * Owns the per-city data bundle. Every new `loadCity` aborts the previous one so a slow
 * response for an old city can never overwrite a newer selection.
 */
export function useCityData(profile: HouseholdProfile): CityDataState {
  const [airData, setAirData] = useState<AirQualityData | null>(null);
  const [recs, setRecs] = useState<RecommendationsResponse | null>(null);
  const [reports, setReports] = useState<CommunityReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const lastParamsRef = useRef<LocationPayload | null>(null);
  const profileRef = useRef(profile);
  const cityRef = useRef<string | null>(null);

  useEffect(() => {
    profileRef.current = profile;
  }, [profile]);

  useEffect(() => () => abortRef.current?.abort(), []);

  const loadCity = useCallback(async (params: LocationPayload) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    lastParamsRef.current = params;
    setLoading(true);
    setError(null);
    try {
      const aq = await api.getAirQuality(params, controller.signal);
      setAirData(aq);
      cityRef.current = aq.location.name;
      const [recRes, repRes] = await Promise.all([
        api.getRecommendations(toLocationPayload(aq.location), profileRef.current, controller.signal),
        api.getCommunityReports(aq.location.name, controller.signal),
      ]);
      setRecs(recRes);
      setReports(repRes.reports);
    } catch (err) {
      if (!isAbortError(err)) setError(describeError(err, 'Failed to load air quality data.'));
    } finally {
      if (abortRef.current === controller) setLoading(false);
    }
  }, []);

  const retry = useCallback(async () => {
    if (lastParamsRef.current) await loadCity(lastParamsRef.current);
  }, [loadCity]);

  const refreshRecommendations = useCallback(
    async (nextProfile: HouseholdProfile) => {
      if (!airData) return;
      try {
        setRecs(await api.getRecommendations(toLocationPayload(airData.location), nextProfile));
      } catch (err) {
        setError(describeError(err, 'Profile saved, but recommendations could not be refreshed.'));
      }
    },
    [airData],
  );

  const addReport = useCallback(async (payload: NewCommunityReport) => {
    const res = await api.addCommunityReport(payload);
    setReports(res.reports);
  }, []);

  const upvoteReport = useCallback(async (reportId: number) => {
    if (!cityRef.current) return;
    const res = await api.upvoteReport(reportId, cityRef.current);
    setReports(res.reports);
  }, []);

  return {
    airData,
    recs,
    reports,
    loading,
    error,
    loadCity,
    retry,
    refreshRecommendations,
    addReport,
    upvoteReport,
    setError,
  };
}
