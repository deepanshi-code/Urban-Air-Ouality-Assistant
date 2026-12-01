import React from 'react';
import { Leaf, LocateFixed, Moon, Sun, Users } from 'lucide-react';
import { CitySearch, type CitySelection } from '../CitySearch';
import { TabNav, type TabItem } from '../TabNav';

interface AppHeaderProps<T extends string> {
  householdName: string;
  darkMode: boolean;
  onToggleTheme: () => void;
  onSelectCity: (city: CitySelection) => void;
  onUseMyLocation: () => void;
  onOpenProfile: () => void;
  profileButtonRef: React.RefObject<HTMLButtonElement>;
  tabs: ReadonlyArray<TabItem<T>>;
  activeTab: T;
  onTabChange: (tab: T) => void;
  tabPrefix: string;
}

/** Sticky banner: brand, city search, location / household / theme controls and the section tabs. */
export function AppHeader<T extends string>({
  householdName,
  darkMode,
  onToggleTheme,
  onSelectCity,
  onUseMyLocation,
  onOpenProfile,
  profileButtonRef,
  tabs,
  activeTab,
  onTabChange,
  tabPrefix,
}: AppHeaderProps<T>) {
  const themeLabel = darkMode ? 'Switch to light theme' : 'Switch to dark theme';
  return (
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
          <CitySearch onSelect={onSelectCity} />
        </div>

        <div className="ml-auto sm:ml-0 flex items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={onUseMyLocation}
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
            onClick={onOpenProfile}
            className="btn-secondary h-9 px-2.5 sm:px-3"
          >
            <Users className="w-4 h-4 text-muted" aria-hidden="true" />
            <span className="sr-only">Household settings:</span>
            <span className="hidden lg:inline max-w-[10rem] truncate">{householdName}</span>
          </button>

          <button type="button" onClick={onToggleTheme} aria-label={themeLabel} title={themeLabel} className="btn-icon">
            {darkMode ? <Sun className="w-4 h-4" aria-hidden="true" /> : <Moon className="w-4 h-4" aria-hidden="true" />}
          </button>
        </div>
      </div>

      <nav aria-label="Dashboard sections" className="max-w-7xl mx-auto px-4 sm:px-6">
        <TabNav tabs={tabs} activeId={activeTab} onChange={onTabChange} label="Dashboard sections" idPrefix={tabPrefix} />
      </nav>
    </header>
  );
}
