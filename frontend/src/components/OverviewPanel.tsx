import type {
  AirQualityData,
  AnswerLanguage,
  HouseholdProfile,
  RecommendationItem,
  RecommendationsResponse,
  TrackerState,
} from '../types/air';
import { ForecastChart } from './ForecastChart';
import { CompareCities } from './overview/CompareCities';
import { CurrentConditions } from './overview/CurrentConditions';
import { DailyBriefing } from './overview/DailyBriefing';
import { DayPlanner } from './overview/DayPlanner';
import { PollutantsCard } from './overview/PollutantsCard';
import { TodaySuggestions } from './overview/TodaySuggestions';
import { Card } from './ui';

interface OverviewPanelProps {
  airData: AirQualityData;
  recs: RecommendationsResponse | null;
  tracker: TrackerState;
  profile: HouseholdProfile;
  language: AnswerLanguage;
  onLanguageChange: (language: AnswerLanguage) => void;
  onToggleAction: (item: RecommendationItem) => void;
  onOpenRoutines: () => void;
  onOpenAssistant: () => void;
  onSelectCity: (name: string) => void;
}

/** Overview tab: briefing, day planner, current conditions, suggestions, forecast, pollutants and city comparison. */
export function OverviewPanel({
  airData,
  recs,
  tracker,
  profile,
  language,
  onLanguageChange,
  onToggleAction,
  onOpenRoutines,
  onOpenAssistant,
  onSelectCity,
}: OverviewPanelProps) {
  const win = airData.ml_forecast.safe_ventilation_window;

  return (
    <div className="space-y-6">
      <DailyBriefing
        location={airData.location}
        profile={profile}
        language={language}
        onLanguageChange={onLanguageChange}
      />

      <DayPlanner location={airData.location} profile={profile} />

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <CurrentConditions airData={airData} />
        <TodaySuggestions
          current={airData.current}
          recs={recs}
          tracker={tracker}
          profile={profile}
          onToggleAction={onToggleAction}
          onOpenRoutines={onOpenRoutines}
          onOpenAssistant={onOpenAssistant}
        />
      </div>

      <Card padded>
        <ForecastChart trajectory={airData.ml_forecast.trajectory} safeWindowLabel={`${win.start_label}–${win.end_label}`} />
      </Card>

      <PollutantsCard airData={airData} />

      <CompareCities currentCity={airData.location.name} onSelectCity={onSelectCity} />
    </div>
  );
}
