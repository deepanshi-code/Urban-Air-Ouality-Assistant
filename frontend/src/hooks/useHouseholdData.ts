import { useCallback, useEffect, useState } from 'react';
import type {
  HealthStatus,
  HouseholdProfile,
  MLExplainability,
  RecommendationItem,
  TrackerState,
} from '../types/air';
import { api } from '../utils/api';

/** Neutral starting point until the household is set up; no health conditions are assumed. */
const DEFAULT_PROFILE: HouseholdProfile = {
  household_name: 'Your household',
  household_size: 3,
  has_children: false,
  has_elderly: false,
  has_asthma: false,
  commute_mode: 'car',
  cooking_fuel: 'gas',
  has_purifier: false,
  home_type: 'apartment',
  budget_tier: 'moderate',
};

const EMPTY_TRACKER: TrackerState = {
  today_completed_ids: [],
  total_actions_completed: 0,
  total_co2_saved_kg: 0,
  total_pm25_avoided_ugm3: 0,
  streak_days: 0,
  recent_logs: [],
};

export interface HouseholdDataState {
  profile: HouseholdProfile;
  tracker: TrackerState;
  mlExplain: MLExplainability | null;
  health: HealthStatus | null;
  /** True once the start-up requests have settled (successfully or not). */
  ready: boolean;
  /** Persists the profile; throws so the caller can show the error inline. */
  saveProfile: (next: HouseholdProfile) => Promise<HouseholdProfile>;
  /** Toggles a recommendation in today's tracker; throws on failure. */
  toggleAction: (item: RecommendationItem, city: string) => Promise<void>;
}

/**
 * City-independent data loaded once at start-up: household profile, impact tracker,
 * model card and service health. Each request falls back independently.
 */
export function useHouseholdData(): HouseholdDataState {
  const [profile, setProfile] = useState<HouseholdProfile>(DEFAULT_PROFILE);
  const [tracker, setTracker] = useState<TrackerState>(EMPTY_TRACKER);
  const [mlExplain, setMlExplain] = useState<MLExplainability | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let mounted = true;
    void Promise.allSettled([api.getProfile(), api.getTracker(), api.getMLExplainability(), api.getHealth()]).then(
      ([prof, trk, exp, hlth]) => {
        if (!mounted) return;
        if (prof.status === 'fulfilled') setProfile(prof.value);
        if (trk.status === 'fulfilled') setTracker(trk.value);
        if (exp.status === 'fulfilled') setMlExplain(exp.value);
        if (hlth.status === 'fulfilled') setHealth(hlth.value);
        setReady(true);
      },
    );
    return () => {
      mounted = false;
    };
  }, []);

  const saveProfile = useCallback(async (next: HouseholdProfile) => {
    const saved = await api.saveProfile(next);
    setProfile(saved);
    return saved;
  }, []);

  const toggleAction = useCallback(async (item: RecommendationItem, city: string) => {
    const updated = await api.toggleAction({
      action_id: item.id,
      title: item.short_label,
      category: item.category,
      city,
      pm25_saved_ugm3: item.pm25_drop_ugm3,
      co2_saved_kg: item.co2_saved_kg_week,
    });
    setTracker(updated);
  }, []);

  return { profile, tracker, mlExplain, health, ready, saveProfile, toggleAction };
}
