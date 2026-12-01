import { ArrowRight, Bot, Check, MessageSquareWarning } from 'lucide-react';
import type { AirQualityData, HouseholdProfile, RecommendationItem, RecommendationsResponse, TrackerState } from '../../types/air';
import { AQI_SOFT, aqiLevel } from '../../utils/aqi';
import { Skeleton } from '../ui';

interface TodaySuggestionsProps {
  current: AirQualityData['current'];
  recs: RecommendationsResponse | null;
  tracker: TrackerState;
  profile: HouseholdProfile;
  onToggleAction: (item: RecommendationItem) => void;
  onOpenRoutines: () => void;
  onOpenAssistant: () => void;
}

/** Top four recommendations as a checklist, with progress for today. */
export function TodaySuggestions({
  current,
  recs,
  tracker,
  profile,
  onToggleAction,
  onOpenRoutines,
  onOpenAssistant,
}: TodaySuggestionsProps) {
  const completed = new Set(tracker.today_completed_ids);
  const topActions = recs?.recommendations.slice(0, 4) ?? [];
  const doneCount = topActions.filter((a) => completed.has(a.id)).length;

  return (
    <section aria-labelledby="suggestions-heading" className="card lg:col-span-5 p-5 sm:p-6 flex flex-col min-w-0">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <h3 id="suggestions-heading" className="text-[15px] font-semibold text-ink tracking-tight">
            Today’s suggestions
          </h3>
          <p className="text-sm text-muted mt-0.5">Tailored for {profile.household_name}</p>
        </div>
        <button type="button" onClick={onOpenRoutines} className="btn-ghost h-8 px-2.5 -mr-2 text-accent hover:text-accent">
          View all<span className="sr-only"> recommendations</span>
          <ArrowRight className="w-3.5 h-3.5" aria-hidden="true" />
        </button>
      </div>

      <p className={`mt-4 rounded-lg px-3 py-2 text-xs font-medium flex items-center gap-2 ${AQI_SOFT[aqiLevel(current.us_aqi)]}`}>
        <MessageSquareWarning className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
        Mask advice: {current.mask_advice}
      </p>

      {recs === null ? (
        <div className="mt-3 space-y-3" aria-hidden="true">
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
          <Skeleton className="h-12" />
        </div>
      ) : topActions.length === 0 ? (
        <p className="mt-3 rounded-lg border border-dashed border-line px-4 py-6 text-center text-sm text-muted">
          No suggestions for these conditions yet.
        </p>
      ) : (
        <ul className="mt-3 divide-y divide-line">
          {topActions.map((item) => {
            const done = completed.has(item.id);
            return (
              <li key={item.id} className="py-3 first:pt-2">
                <button
                  type="button"
                  aria-pressed={done}
                  onClick={() => onToggleAction(item)}
                  className="w-full flex items-start gap-3 text-left rounded-lg group"
                >
                  <span
                    aria-hidden="true"
                    className={`mt-0.5 w-5 h-5 shrink-0 rounded-md border flex items-center justify-center transition-colors motion-reduce:transition-none ${
                      done ? 'bg-accent border-accent text-accent-ink' : 'border-line-strong group-hover:border-accent'
                    }`}
                  >
                    {done && <Check className="w-3.5 h-3.5" strokeWidth={3} />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className={`block text-sm font-medium ${done ? 'text-muted line-through' : 'text-ink'}`}>
                      {item.short_label}
                    </span>
                    <span className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted num">
                      <span>{item.category}</span>
                      <span>−{item.lung_dose_drop_pct}% inhaled dose</span>
                      <span>−{item.co2_saved_kg_week} kg CO₂e/wk</span>
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      <div className="mt-auto pt-4 border-t border-line space-y-3">
        <div>
          <div className="flex justify-between text-xs text-muted mb-1.5">
            <span>Completed today</span>
            <span className="num font-medium text-ink">
              {doneCount} of {topActions.length}
            </span>
          </div>
          <div
            role="progressbar"
            aria-label="Suggestions completed today"
            aria-valuemin={0}
            aria-valuemax={topActions.length}
            aria-valuenow={doneCount}
            className="h-1.5 rounded-full bg-raised overflow-hidden"
          >
            <div
              className="h-full rounded-full bg-accent transition-all motion-reduce:transition-none"
              style={{ width: `${topActions.length ? (doneCount / topActions.length) * 100 : 0}%` }}
            />
          </div>
        </div>
        <button type="button" onClick={onOpenAssistant} className="btn-primary w-full">
          <Bot className="w-4 h-4" aria-hidden="true" /> Ask the assistant
        </button>
      </div>
    </section>
  );
}
