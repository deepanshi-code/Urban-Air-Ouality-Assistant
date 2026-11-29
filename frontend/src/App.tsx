import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import { Bot, BrainCircuit, Compass, Leaf, LocateFixed, Moon, Sliders, Sun, Users } from 'lucide-react';
import type {
  AirQualityData,
  CommunityReport,
  HealthStatus,
  HouseholdProfile,
  LocationPayload,
  MLExplainability,
  RecommendationItem,
  RecommendationsResponse,
  TrackerState,
} from './types/air';
import { DEFAULT_CITY } from './constants';
import { api, describeError, isAbortError, toLocationPayload, type NewCommunityReport } from './utils/api';
import { CitySearch, type CitySelection } from './components/CitySearch';
import { ErrorAlert } from './components/ErrorAlert';
import { Skeleton } from './components/ui';
import { OverviewPanel } from './components/OverviewPanel';
import { ProfileModal } from './components/ProfileModal';
import { TabNav, panelDomId, tabDomId, type TabItem } from './components/TabNav';

// Non-default tabs are code-split so the first paint only ships the overview.
const AssistantChat = lazy(() => import('./components/AssistantChat').then((m) => ({ default: m.AssistantChat })));
const WhatIfSimulator = lazy(() =>
  import('./components/WhatIfSimulator').then((m) => ({ default: m.WhatIfSimulator })),
);
const RecommendationsHub = lazy(() =>
  import('./components/RecommendationsHub').then((m) => ({ default: m.RecommendationsHub })),
);
const CommunityTracker = lazy(() =>
  import('./components/CommunityTracker').then((m) => ({ default: m.CommunityTracker })),
);
const ModelLab = lazy(() => import('./components/ModelLab').then((m) => ({ default: m.ModelLab })));

export type ActiveTab = 'overview' | 'assistant' | 'simulator' | 'routines' | 'community' | 'ml-lab';

const TAB_PREFIX = 'dashboard';

export const NAV_ITEMS: ReadonlyArray<TabItem<ActiveTab>> = [
  { id: 'overview', label: 'Overview', icon: Compass },
  { id: 'assistant', label: 'GenAI Assistant', icon: Bot },
  { id: 'simulator', label: 'Choice Simulator', icon: Sliders },
  { id: 'routines', label: 'Routines & Swaps', icon: Leaf },
  { id: 'community', label: 'Community & Tracker', icon: Users },
  { id: 'ml-lab', label: 'AI Model Lab', icon: BrainCircuit },
];

const PRESET_CITIES = ['New Delhi', 'Lahore', 'Beijing', 'London', 'Los Angeles', 'Krakow', 'Mexico City', 'Seoul'];

const DEFAULT_PROFILE: HouseholdProfile = {
  household_name: 'Sharma Family',
  household_size: 4,
  has_children: true,
  has_elderly: false,
  has_asthma: true,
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

const THEME_KEY = 'uaqa-theme';

/** Saved choice first, then the operating-system preference. Storage access may throw (privacy modes). */
function initialDarkMode(): boolean {
  try {
    const saved = localStorage.getItem(THEME_KEY);
    if (saved === 'dark' || saved === 'light') return saved === 'dark';
  } catch {
    /* fall through to system preference */
  }
  return typeof window.matchMedia === 'function' && window.matchMedia('(prefers-color-scheme: dark)').matches;
}

function TabFallback() {
  return (
    <div role="status" className="card p-8 text-center text-sm text-muted">
      Loading section…
    </div>
  );
}

export default function App() {
  const [darkMode, setDarkMode] = useState(initialDarkMode);
  const [activeTab, setActiveTab] = useState<ActiveTab>('overview');
  const [airData, setAirData] = useState<AirQualityData | null>(null);
  const [recs, setRecs] = useState<RecommendationsResponse | null>(null);
  const [profile, setProfile] = useState<HouseholdProfile>(DEFAULT_PROFILE);
  const [tracker, setTracker] = useState<TrackerState>(EMPTY_TRACKER);
  const [reports, setReports] = useState<CommunityReport[]>([]);
  const [mlExplain, setMlExplain] = useState<MLExplainability | null>(null);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [profileModalOpen, setProfileModalOpen] = useState(false);

  const profileButtonRef = useRef<HTMLButtonElement>(null);
  const bundleAbortRef = useRef<AbortController | null>(null);
  const lastParamsRef = useRef<LocationPayload>({ city: DEFAULT_CITY });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
    document.documentElement.classList.toggle('light', !darkMode);
    try {
      localStorage.setItem(THEME_KEY, darkMode ? 'dark' : 'light');
    } catch {
      /* non-essential preference */
    }
  }, [darkMode]);

  const loadCityBundle = useCallback(async (params: LocationPayload, currentProfile: HouseholdProfile) => {
    // Abort the previous city's requests so a slow response can't overwrite a newer selection.
    bundleAbortRef.current?.abort();
    const controller = new AbortController();
    bundleAbortRef.current = controller;
    lastParamsRef.current = params;
    setLoading(true);
    setError(null);
    try {
      const aq = await api.getAirQuality(params, controller.signal);
      setAirData(aq);
      const [recRes, repRes] = await Promise.all([
        api.getRecommendations(toLocationPayload(aq.location), currentProfile, controller.signal),
        api.getCommunityReports(aq.location.name, controller.signal),
      ]);
      setRecs(recRes);
      setReports(repRes.reports);
    } catch (err) {
      if (!isAbortError(err)) setError(describeError(err, 'Failed to load air quality data.'));
    } finally {
      if (bundleAbortRef.current === controller) setLoading(false);
    }
  }, []);

  useEffect(() => {
    let mounted = true;
    void (async () => {
      const [prof, trk, exp, hlth] = await Promise.allSettled([
        api.getProfile(),
        api.getTracker(),
        api.getMLExplainability(),
        api.getHealth(),
      ]);
      if (!mounted) return;
      const startProfile = prof.status === 'fulfilled' ? prof.value : DEFAULT_PROFILE;
      setProfile(startProfile);
      if (trk.status === 'fulfilled') setTracker(trk.value);
      if (exp.status === 'fulfilled') setMlExplain(exp.value);
      if (hlth.status === 'fulfilled') setHealth(hlth.value);
      await loadCityBundle({ city: DEFAULT_CITY }, startProfile);
    })();
    return () => {
      mounted = false;
      bundleAbortRef.current?.abort();
    };
  }, [loadCityBundle]);

  const handleSelectCity = (item: CitySelection) => {
    void loadCityBundle({ city: item.name, lat: item.lat, lon: item.lon, country: item.country }, profile);
  };

  const handleUseMyLocation = () => {
    if (!navigator.geolocation) {
      setError('Geolocation is not supported by this browser.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        void loadCityBundle(
          { lat: pos.coords.latitude, lon: pos.coords.longitude, city: 'Your Location' },
          profile,
        );
      },
      () => setError('Location permission denied — pick a city from search or presets.'),
    );
  };

  /** Throws on failure so the profile dialog can show the error inline. */
  const handleSaveProfile = async (nextProfile: HouseholdProfile) => {
    const saved = await api.saveProfile(nextProfile);
    setProfile(saved);
    if (airData) {
      try {
        setRecs(await api.getRecommendations(toLocationPayload(airData.location), saved));
      } catch (err) {
        setError(describeError(err, 'Profile saved, but recommendations could not be refreshed.'));
      }
    }
  };

  const handleToggleAction = useCallback(
    async (item: RecommendationItem) => {
      try {
        const updated = await api.toggleAction({
          action_id: item.id,
          title: item.short_label,
          category: item.category,
          city: airData?.location.name ?? 'City',
          pm25_saved_ugm3: item.pm25_drop_ugm3,
          co2_saved_kg: item.co2_saved_kg_week,
        });
        setTracker(updated);
      } catch (err) {
        setError(describeError(err, 'Could not update your tracker.'));
      }
    },
    [airData],
  );

  const handleAddReport = async (payload: NewCommunityReport) => {
    const res = await api.addCommunityReport(payload);
    setReports(res.reports);
  };

  const handleUpvote = async (reportId: number) => {
    if (!airData) return;
    const res = await api.upvoteReport(reportId, airData.location.name);
    setReports(res.reports);
  };

  const genai = health?.genai ?? null;
  const activeCity = airData?.location.name.toLowerCase();

  const liveAnnouncement = airData
    ? `Showing ${airData.location.name}, ${airData.location.country}. AQI ${airData.current.us_aqi}, ${airData.current.category}.`
    : loading
      ? 'Loading air quality data…'
      : '';

  const renderPanel = (tab: ActiveTab): React.ReactNode => {
    if (!airData) return null;
    switch (tab) {
      case 'overview':
        return (
          <OverviewPanel
            airData={airData}
            recs={recs}
            tracker={tracker}
            profile={profile}
            onToggleAction={handleToggleAction}
            onOpenRoutines={() => setActiveTab('routines')}
            onOpenAssistant={() => setActiveTab('assistant')}
          />
        );
      case 'assistant':
        return <AssistantChat key={airData.location.name} airData={airData} profile={profile} genai={genai} />;
      case 'simulator':
        return <WhatIfSimulator airData={airData} profile={profile} />;
      case 'routines':
        return recs ? (
          <RecommendationsHub
            recommendations={recs.recommendations}
            completedIds={tracker.today_completed_ids}
            onToggleDone={handleToggleAction}
          />
        ) : (
          <TabFallback />
        );
      case 'community':
        return (
          <CommunityTracker
            city={airData.location.name}
            tracker={tracker}
            reports={reports}
            onAddReport={handleAddReport}
            onUpvote={handleUpvote}
          />
        );
      case 'ml-lab':
        return <ModelLab explain={mlExplain} />;
    }
  };

  const isLive = airData?.data_source === 'open-meteo-live';

  return (
    <div className="min-h-screen flex flex-col">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:px-4 focus:py-2 focus:rounded-lg focus:bg-accent focus:text-accent-ink focus:font-medium"
      >
        Skip to main content
      </a>

      <header className="sticky top-0 z-30 glass-panel border-b">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 py-2.5 sm:py-0 sm:h-14 flex flex-wrap sm:flex-nowrap items-center gap-x-3 gap-y-2.5">
          <div className="flex items-center gap-2.5 min-w-0 shrink-0">
            <div aria-hidden="true" className="w-8 h-8 rounded-lg bg-accent text-accent-ink flex items-center justify-center">
              <Leaf className="w-4 h-4" />
            </div>
            <h1 className="text-[15px] font-semibold tracking-tight text-ink truncate">
              <span className="md:hidden">Urban Air</span>
              <span className="hidden md:inline">Urban Air Quality Assistant</span>
            </h1>
          </div>

          <div className="order-last sm:order-none w-full sm:w-auto sm:flex-1 flex sm:justify-center min-w-0">
            <CitySearch onSelect={handleSelectCity} />
          </div>

          <div className="ml-auto sm:ml-0 flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={handleUseMyLocation}
              aria-label="Use my current location"
              title="Use my current location"
              className="btn-icon"
            >
              <LocateFixed className="w-4 h-4" aria-hidden="true" />
            </button>

            <button
              ref={profileButtonRef}
              type="button"
              aria-haspopup="dialog"
              onClick={() => setProfileModalOpen(true)}
              className="btn-secondary h-9 px-2.5 sm:px-3"
            >
              <Users className="w-4 h-4 text-muted" aria-hidden="true" />
              <span className="sr-only">Household settings:</span>
              <span className="hidden lg:inline max-w-[10rem] truncate">{profile.household_name}</span>
            </button>

            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              aria-label={darkMode ? 'Switch to light theme' : 'Switch to dark theme'}
              title={darkMode ? 'Light theme' : 'Dark theme'}
              className="btn-icon"
            >
              {darkMode ? <Sun className="w-4 h-4" aria-hidden="true" /> : <Moon className="w-4 h-4" aria-hidden="true" />}
            </button>
          </div>
        </div>

        <nav aria-label="Dashboard sections" className="max-w-7xl mx-auto px-4 sm:px-6">
          <TabNav tabs={NAV_ITEMS} activeId={activeTab} onChange={setActiveTab} label="Dashboard sections" idPrefix={TAB_PREFIX} />
        </nav>
      </header>

      <main id="main-content" tabIndex={-1} className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6 outline-none">
        <p role="status" aria-live="polite" className="sr-only">
          {liveAnnouncement}
        </p>

        <div className="space-y-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 text-sm text-muted min-w-0">
            {airData ? (
              <>
                <span className="font-medium text-ink">
                  {airData.location.name}
                  {airData.location.country ? `, ${airData.location.country}` : ''}
                </span>
                <span aria-hidden="true">·</span>
                <span className="num">Updated {airData.updated_at}</span>
                <span className={`badge ${isLive ? 'bg-aqi-good/10 text-aqi-good' : 'bg-raised text-ink-2'}`}>
                  <span aria-hidden="true" className={`w-1.5 h-1.5 rounded-full ${isLive ? 'bg-aqi-good' : 'bg-muted'}`} />
                  {isLive ? 'Live data' : 'Modelled estimate'}
                </span>
                <span className="badge bg-accent/10 text-accent" data-testid="engine-badge">
                  {genai?.enabled ? 'Gemini' : 'Local AI'}
                </span>
              </>
            ) : (
              <span>Loading location…</span>
            )}
          </div>

          <div
            role="group"
            aria-labelledby="preset-label"
            className="flex items-center gap-1.5 overflow-x-auto no-scrollbar -mx-4 px-4 sm:mx-0 sm:px-0"
          >
            <span id="preset-label" className="text-xs text-muted mr-1 shrink-0">
              Winter smog hotspots
            </span>
            {PRESET_CITIES.map((city) => (
              <button
                type="button"
                key={city}
                aria-pressed={activeCity === city.toLowerCase()}
                onClick={() => handleSelectCity({ name: city })}
                className="chip"
              >
                {city}
              </button>
            ))}
          </div>
        </div>

        {error && <ErrorAlert message={error} onRetry={() => void loadCityBundle(lastParamsRef.current, profile)} />}

        {loading && !airData ? (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Skeleton className="lg:col-span-7 h-80" />
            <Skeleton className="lg:col-span-5 h-80" />
          </div>
        ) : (
          airData &&
          NAV_ITEMS.map((tab) => {
            const active = tab.id === activeTab;
            return (
              <div
                key={tab.id}
                role="tabpanel"
                id={panelDomId(TAB_PREFIX, tab.id)}
                aria-labelledby={tabDomId(TAB_PREFIX, tab.id)}
                hidden={!active}
                tabIndex={0}
              >
                {active && (
                  <>
                    {tab.id !== 'overview' && tab.id !== 'routines' && <h2 className="sr-only">{tab.label}</h2>}
                    <Suspense fallback={<TabFallback />}>{renderPanel(tab.id)}</Suspense>
                  </>
                )}
              </div>
            );
          })
        )}
      </main>

      <footer className="border-t border-line">
        <p className="max-w-7xl mx-auto px-4 sm:px-6 py-5 text-xs text-muted">
          Air quality data from Open-Meteo. Guidance is informational and not a substitute for medical advice.
          {genai?.enabled ? ` Conversational AI by Google Gemini (${genai.model}).` : ''}
        </p>
      </footer>

      <ProfileModal
        open={profileModalOpen}
        profile={profile}
        genai={genai}
        onSaveProfile={handleSaveProfile}
        onClose={() => setProfileModalOpen(false)}
        returnFocusRef={profileButtonRef}
      />
    </div>
  );
}
