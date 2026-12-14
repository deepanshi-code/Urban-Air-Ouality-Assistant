import React, { Suspense, lazy, useCallback, useEffect, useRef, useState } from 'react';
import { Bot, BrainCircuit, Compass, Leaf, Sliders, Users } from 'lucide-react';
import type { HouseholdProfile, RecommendationItem } from './types/air';
import { DEFAULT_CITY, SETUP_STORAGE_KEY } from './constants';
import { readStorage, writeStorage } from './utils/storage';
import { describeError } from './utils/api';
import { useCityData } from './hooks/useCityData';
import { useHouseholdData } from './hooks/useHouseholdData';
import { useLanguage } from './hooks/useLanguage';
import { useTheme } from './hooks/useTheme';
import type { CitySelection } from './components/CitySearch';
import { ErrorAlert } from './components/ErrorAlert';
import { AppHeader } from './components/layout/AppHeader';
import { LocationBar } from './components/layout/LocationBar';
import { SetupPrompt } from './components/layout/SetupPrompt';
import { OverviewPanel } from './components/OverviewPanel';
import { ProfileModal } from './components/ProfileModal';
import { panelDomId, tabDomId, type TabItem } from './components/TabNav';
import { Skeleton } from './components/ui';

// Non-default tabs are code-split so the first paint only ships the overview.
const AssistantChat = lazy(() => import('./components/assistant/AssistantChat').then((m) => ({ default: m.AssistantChat })));
const WhatIfSimulator = lazy(() => import('./components/WhatIfSimulator').then((m) => ({ default: m.WhatIfSimulator })));
const RecommendationsHub = lazy(() =>
  import('./components/RecommendationsHub').then((m) => ({ default: m.RecommendationsHub })),
);
const CommunityTracker = lazy(() =>
  import('./components/community/CommunityTracker').then((m) => ({ default: m.CommunityTracker })),
);
const ModelLab = lazy(() => import('./components/ModelLab').then((m) => ({ default: m.ModelLab })));

type ActiveTab = 'overview' | 'assistant' | 'simulator' | 'routines' | 'community' | 'ml-lab';

const TAB_PREFIX = 'dashboard';

const NAV_ITEMS: ReadonlyArray<TabItem<ActiveTab>> = [
  { id: 'overview', label: 'Overview', icon: Compass },
  { id: 'assistant', label: 'GenAI Assistant', icon: Bot },
  { id: 'simulator', label: 'Choice Simulator', icon: Sliders },
  { id: 'routines', label: 'Routines & Swaps', icon: Leaf },
  { id: 'community', label: 'Community & Tracker', icon: Users },
  { id: 'ml-lab', label: 'AI Model Lab', icon: BrainCircuit },
];

function TabFallback() {
  return (
    <div role="status" className="card p-6 space-y-3">
      <span className="sr-only">Loading section…</span>
      <Skeleton className="h-5 w-1/3" />
      <Skeleton className="h-24" />
    </div>
  );
}

export default function App() {
  const { darkMode, toggleTheme } = useTheme();
  const [language, setLanguage] = useLanguage();
  const household = useHouseholdData();
  const { profile, tracker, health, ready } = household;
  const city = useCityData(profile);
  const { airData, recs, reports, loading, error, loadCity, setError } = city;
  const [activeTab, setActiveTab] = useState<ActiveTab>('overview');
  const [profileModalOpen, setProfileModalOpen] = useState(false);
  const profileButtonRef = useRef<HTMLButtonElement>(null);

  // The first city loads once the household profile is known, so recommendations are personalised.
  useEffect(() => {
    if (ready) void loadCity({ city: DEFAULT_CITY });
  }, [ready, loadCity]);

  const handleSelectCity = useCallback(
    (item: CitySelection) => void loadCity({ city: item.name, lat: item.lat, lon: item.lon, country: item.country }),
    [loadCity],
  );

  const handleUseMyLocation = () => {
    if (!navigator.geolocation) {
      setError('Geolocation is not supported by this browser.');
      return;
    }
    navigator.geolocation.getCurrentPosition(
      (pos) => void loadCity({ lat: pos.coords.latitude, lon: pos.coords.longitude, city: 'Your Location' }),
      () => setError('Location permission denied — pick a city from search or presets.'),
    );
  };

  /** Throws on failure so the profile dialog can show the error inline. */
  const [setupDone, setSetupDone] = useState(() => readStorage(SETUP_STORAGE_KEY) === '1');
  const finishSetup = () => {
    writeStorage(SETUP_STORAGE_KEY, '1');
    setSetupDone(true);
  };

  const handleSaveProfile = async (nextProfile: HouseholdProfile) => {
    const saved = await household.saveProfile(nextProfile);
    finishSetup();
    await city.refreshRecommendations(saved);
  };

  const handleToggleAction = async (item: RecommendationItem) => {
    try {
      await household.toggleAction(item, airData?.location.name ?? 'City');
    } catch (err) {
      setError(describeError(err, 'Could not update your tracker.'));
    }
  };

  const genai = health?.genai ?? null;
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
            language={language}
            onLanguageChange={setLanguage}
            onToggleAction={(item) => void handleToggleAction(item)}
            onOpenRoutines={() => setActiveTab('routines')}
            onOpenAssistant={() => setActiveTab('assistant')}
            onSelectCity={(name) => handleSelectCity({ name })}
          />
        );
      case 'assistant':
        return (
          <AssistantChat
            key={airData.location.name}
            airData={airData}
            profile={profile}
            genai={genai}
            language={language}
            onLanguageChange={setLanguage}
          />
        );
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
            onAddReport={city.addReport}
            onUpvote={city.upvoteReport}
          />
        );
      case 'ml-lab':
        return <ModelLab explain={household.mlExplain} />;
    }
  };

  return (
    <div className="min-h-screen flex flex-col overflow-x-clip">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-[60] focus:px-4 focus:py-2 focus:rounded-lg focus:bg-accent focus:text-accent-ink focus:font-medium"
      >
        Skip to main content
      </a>

      <AppHeader
        householdName={profile.household_name}
        darkMode={darkMode}
        onToggleTheme={toggleTheme}
        onSelectCity={handleSelectCity}
        onUseMyLocation={handleUseMyLocation}
        onOpenProfile={() => setProfileModalOpen(true)}
        profileButtonRef={profileButtonRef}
        tabs={NAV_ITEMS}
        activeTab={activeTab}
        onTabChange={setActiveTab}
        tabPrefix={TAB_PREFIX}
      />

      <main id="main-content" tabIndex={-1} className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6 outline-none">
        <p role="status" aria-live="polite" className="sr-only">
          {liveAnnouncement}
        </p>

        <LocationBar airData={airData} genai={genai} onSelectPreset={(name) => handleSelectCity({ name })} />

        {airData && !setupDone && <SetupPrompt onSetUp={() => setProfileModalOpen(true)} onDismiss={finishSetup} />}

        {error && <ErrorAlert message={error} onRetry={() => void city.retry()} />}

        {loading && !airData ? (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6" aria-hidden="true">
            <Skeleton className="lg:col-span-12 h-40" />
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
                className="motion-safe:animate-fade-in"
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
